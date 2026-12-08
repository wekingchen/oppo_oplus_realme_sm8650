# Ace 3 Pro / SM8650 OKI 独立维护
## 不可违反的上游隔离原则
- main 仅跟踪 cctv18/oppo_oplus_realme_sm8650 的 main；不直接修改、删除、重命名上游任何已有文件。
- dev 只通过新增 wekingchen/ 和 .github/workflows/wekingchen-*.yml 文件扩展；补丁只作用于 CI 临时内核源码，不改仓库上游文件。
- 上游同步使用快进 main，再合并 main 到 dev；若上游新增路径与本地路径冲突，停止并人工迁移自有文件，禁止覆盖上游。同步后运行隔离门禁。
- PR #85 不整体合入：仅提取与 6.1.157 启动及容器有关的改动；保留来源和固定版本。
- 禁止为了通过门禁禁用 MODVERSIONS、强制加载厂商模块或跳过必要补丁；不得把编译成功称为真机稳定。
## 当前阶段
第一阶段仅生成未内置 Root 的诊断 Image、配置与符号表，不发布刷机包，不修改手机分区。实际 Root 方案待真机信息确认。源码基线为 Nord 5 SM8635 6.1.157，不能视为 PJX110 官方完整源码。ColorOS 17 HMBIRD 模块缺失风险仍待核实。
在 Actions 中运行「Ace 3 Pro / 6.1.157 诊断构建」；分支上的 push 也触发。如 Fork Actions 未启用，需要在 GitHub Actions 页面启用。工作流在 dev 合入前仍属于实验。
## 真机只读采集
```
adb shell uname -a
adb shell getprop ro.product.model
adb shell getprop ro.build.version.release
adb shell getprop ro.build.version.incremental
adb shell getprop ro.boot.slot_suffix
adb shell su -c id
adb pull /proc/config.gz ace3pro-config.gz
adb shell cat /proc/modules
```
后续需当前版本 boot、vendor_boot、init_boot（若存在）、vendor_dlkm/system_dlkm 模块及原厂配置，比较模块导入符号 CRC、关键结构偏移和调度器。不要公开含设备标识或私密数据的镜像。
验收顺序：源码及配置门禁 → 模块 ABI 校验 → 匹配原厂 boot 的候选包 → 真机开机/基础硬件/Root → DroidSpaces 实际容器与 NAT/DNS、存储、暂停恢复 → LKG。CPU/PID 限额不得主动开启，除非完整证明 ABI 安全。
## 来源
- https://github.com/cctv18/oppo_oplus_realme_sm8650/pull/85 @ 84338c35b25d6d4c639d0343f3b6d84a1e20a9a5
- https://github.com/ravindu644/Droidspaces-OSS/blob/main/Documentation/zh-CN/Kernel-Configuration.md
- 固定依赖见 build.sh。首次构建尚未验证；所有产物均为诊断用途。
