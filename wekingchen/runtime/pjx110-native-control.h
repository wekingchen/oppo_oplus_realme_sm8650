/* SPDX-License-Identifier: GPL-2.0-only */
/* Included at bpf_scx_reg: existing SCX state machine owns task transitions.
 * Diagnostic-only control; bounded stock integer input, not full stock lifecycle.
 */
#include <linux/capability.h>
#include <linux/user_namespace.h>
#include <linux/proc_fs.h>
#include <linux/uaccess.h>

static bool pjx110_dsq_empty(struct scx_dispatch_q *dsq)
{
    unsigned long flags;
    bool empty;
    raw_spin_lock_irqsave(&dsq->lock,flags);
    empty=!dsq->nr && list_empty(&dsq->fifo) && !rb_first_cached(&dsq->priq);
    raw_spin_unlock_irqrestore(&dsq->lock,flags);
    return empty;
}

/* Never reset or clear a live queue. The existing disable worker cycles
 * tasks through dequeue/enqueue, switches class, and synchronizes RCU.
 * This check is a postcondition, not a substitute for that drain. */
static bool pjx110_queues_empty(void)
{
    int i;
    for (i=0;i<PJX110_GLOBAL_COUNT;i++)
        if (!pjx110_dsq_empty(&pjx110_gdsqs[i])) return false;
    for_each_possible_cpu(i)
        if (!pjx110_dsq_empty(&per_cpu(pjx110_pcp,i))) return false;
    return true;
}

static void pjx110_refresh_owner(void)
{
    lockdep_assert_held(&pjx110_control_lock);
    /* Native watchdog/sysrq disable can complete asynchronously. BPF
     * remains registered until its own unreg, even after runtime failure. */
    if (READ_ONCE(pjx110_owner)==PJX_OWNER_NATIVE &&
        scx_ops_enable_state()==SCX_OPS_DISABLED) {
        /* DISABLED can be published before the worker finishes its tail.
         * Flush before owner reuse so late reset cannot clobber new state. */
        kthread_flush_work(&scx_ops_disable_work);
        if (scx_ops_enable_state()==SCX_OPS_DISABLED && pjx110_queues_empty())
            WRITE_ONCE(pjx110_owner,PJX_OWNER_NONE);
    }
}

static int bpf_scx_reg(void *kdata)
{
    int ret;
    mutex_lock(&pjx110_control_lock);
    pjx110_refresh_owner();
    if (READ_ONCE(pjx110_owner)!=PJX_OWNER_NONE || !pjx110_queues_empty()) {
        ret=-EBUSY;
        goto out;
    }
    WRITE_ONCE(pjx110_owner,PJX_OWNER_BPF);
    ret=scx_ops_enable(kdata);
    if (ret)
        WRITE_ONCE(pjx110_owner,PJX_OWNER_NONE);
out:
    mutex_unlock(&pjx110_control_lock);
    return ret;
}

static void bpf_scx_unreg(void *kdata)
{
    mutex_lock(&pjx110_control_lock);
    if (READ_ONCE(pjx110_owner)==PJX_OWNER_BPF) {
        scx_ops_disable(SCX_EXIT_UNREG);
        kthread_flush_work(&scx_ops_disable_work);
        WRITE_ONCE(pjx110_owner,PJX_OWNER_NONE);
    }
    mutex_unlock(&pjx110_control_lock);
}

static int pjx110_native_set(bool enable)
{
    /* No BPF callbacks. Existing no-enqueue/no-dispatch core path routes
     * tasks to the native adapter only once SCX is fully enabled. */
    struct sched_ext_ops ops={.name="pjx110_diag"};
    int ret=0;
    if (!pjx110_requested || !pjx110_topology_ok)
        return -EOPNOTSUPP;
    if (!ns_capable(&init_user_ns,CAP_SYS_ADMIN))
        return -EPERM;
    if (mutex_lock_interruptible(&pjx110_control_lock))
        return -ERESTARTSYS;
    pjx110_refresh_owner();
    if (READ_ONCE(pjx110_owner)==PJX_OWNER_BPF) {
        ret=-EBUSY;
        goto out;
    }
    if (enable) {
        if (!pjx110_vendor_ready()) {
            pjx110_provider_failed();
            ret=-EAGAIN;
            goto out;
        }
        if (pjx110_active()) goto out;
        if (scx_ops_enable_state()!=SCX_OPS_DISABLED) {
            ret=-EBUSY;
            goto out;
        }
        if (!pjx110_queues_empty()) {
            ret=-EUCLEAN;
            goto out;
        }
        pjx110_reset_load();
        pjx110_reset_rounds();
        WRITE_ONCE(pjx110_owner,PJX_OWNER_NATIVE);
        ret=scx_ops_enable(&ops);
        if (ret) pjx110_refresh_owner();
        else if (scx_ops_enable_state()!=SCX_OPS_ENABLED) {
            ret=-EIO;
            pjx110_refresh_owner();
        } else if (!pjx110_vendor_ready()) {
            /* Provider may have gone away during the sleeping enable.
             * Do not report success; use the common asynchronous exit.
             * The control mutex is never acquired by the disable worker. */
            pjx110_provider_failed();
            ret=-EAGAIN;
        } else if (!pjx110_active()) {
            /* An error can be latched before the disable worker changes
             * the visible scheduler enable state. Do not report success. */
            ret=-EAGAIN;
        }
    } else if (READ_ONCE(pjx110_owner)==PJX_OWNER_NATIVE) {
        if (scx_ops_enable_state()!=SCX_OPS_DISABLED)
            scx_ops_disable(SCX_EXIT_UNREG);
        kthread_flush_work(&scx_ops_disable_work);
        if (scx_ops_enable_state()!=SCX_OPS_DISABLED || !pjx110_queues_empty())
            ret=-EUCLEAN;
        else
            WRITE_ONCE(pjx110_owner,PJX_OWNER_NONE);
    }
out:
    mutex_unlock(&pjx110_control_lock);
    return ret;
}

static ssize_t pjx110_native_read(struct file *file,char __user *buf,
                                  size_t len,loff_t *pos)
{
    char state[2]={ '0','\n' };
    if (pjx110_active())
        state[0]='1';
    return simple_read_from_buffer(buf,len,pos,state,sizeof(state));
}

static ssize_t pjx110_native_write(struct file *file,const char __user *buf,
                                   size_t len,loff_t *pos)
{
    bool enable;
    int ret;
    /* Bounded, single-value diagnostic command, not stock proc protocol. */
    if (!len || len>8 || *pos) return -EINVAL;
    ret=kstrtobool_from_user(buf,len,&enable);
    if (ret) return ret;
    ret=pjx110_native_set(enable);
    return ret ? ret : len;
}

static const struct proc_ops pjx110_native_proc_ops={
    .proc_read=pjx110_native_read,
    .proc_write=pjx110_native_write,
    .proc_lseek=no_llseek,
};

/* Stock slim_common_write accepts up to four bytes, parses a signed
 * integer (base 0), and invokes ext_ctrl(value != 0). Expose that input
 * contract only for the explicit diagnostic boot. Actual state is read
 * from the existing SCX lifecycle, not an uncommitted request variable.
 * Keep the narrower permissions and real failure errno. */
static ssize_t pjx110_stock_enable_write(struct file *file,const char __user *buf,
                                         size_t len,loff_t *pos)
{
    char input[5]={0};
    int value,ret;
    if (!len || len>4 || *pos) return -EINVAL;
    if (copy_from_user(input,buf,len)) return -EFAULT;
    ret=kstrtoint(strstrip(input),0,&value);
    if (ret) return ret;
    ret=pjx110_native_set(value!=0);
    return ret ? ret : len;
}

static const struct proc_ops pjx110_stock_enable_ops={
    .proc_read=pjx110_native_read,
    .proc_write=pjx110_stock_enable_write,
    .proc_lseek=no_llseek,
};

static int __init pjx110_native_control_init(void)
{
    struct proc_dir_entry *diag;
    if (!pjx110_requested || !pjx110_topology_ok) return 0;
    if (!hmbird_dir) return -ENODEV;
    diag=proc_create("pjx110_native_enable",0600,hmbird_dir,&pjx110_native_proc_ops);
    if (!diag) return -ENOMEM;
    if (!proc_create("scx_enable",0600,hmbird_dir,&pjx110_stock_enable_ops)) {
        proc_remove(diag);
        return -EEXIST;
    }
    return 0;
}
late_initcall(pjx110_native_control_init);
