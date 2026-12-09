# Ace 3 Pro / SM8650 OKI 独立维护
## 不可违反的上游隔离原则
- main 仅跟踪 cctv18/oppo_oplus_realme_sm8650 的 main；不直接修改、删除、重命名上游任何已有文件。
- dev 只通过新增 wekingchen/ 和 .github/workflows/wekingchen-*.yml 文件扩展；补丁只作用于 CI 临时内核源码，不改仓库上游文件。
- 上游同步使用快进 main，再合并 main 到 dev；若上游新增路径与本地路径冲突，停止并人工迁移自有文件，禁止覆盖上游。同步后运行隔离门禁。
- PR #85 不整体合入：仅提取与 6.1.157 启动及容器有关的改动；保留来源和固定版本。
- 禁止为了通过门禁禁用 MODVERSIONS、强制加载厂商模块或跳过必要补丁；不得把编译成功称为真机稳定。
## 当前阶段
已完成基础诊断构建和版本后缀修复（Run 48075935359 / 48081813311）。真机为 PJX110 ColorOS 16，APatch Root；当前候选基线是 Nord 5 SM8635 6.1.157，不是完整 PJX110 官方源码。第十五轮 48236430532 已完成16/16已知缺口 CRC、15610导出回归、17种直接成员布局和6处关键偏移检查；486个已采模块的24091项版本依赖全部匹配。仍为 SLIM=y/HMBIRD=n，原厂内建启停和动态调度语义未恢复，禁止交付刷机包。详情见 PJX110-16.0.5.1301.md。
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
- 固定依赖见 build.sh。基础构建已验证；所有产物仍为诊断用途。

## 构建加速与缓存
- Ubuntu 24.04 的 apt 依赖清单独立于内核配置：ci/apt-packages.txt。与此前八个直接依赖完全一致。
- Actions 按 runner OS/架构、Ubuntu 版本、依赖清单哈希和 UTC 周恢复/保存 .deb 缓存，跨周可回退同依赖清单的旧缓存。缓存不包含 dpkg 数据库、系统目录或构建产物。
- 每次仍更新有签名的 apt 索引，由 apt 检验包版本和校验和；仅下载缺失/过期包。缓存异常不放宽签名或完整性检查。
- Ubuntu 24.04 amd64 runner 使用临时独立签名源清单，明确指定 archive.ubuntu.com 的 noble/noble-updates/noble-security，失败切换至 us.archive.ubuntu.com；不读取 runner 的区域 mirror+file 列表或第三方源，不修改系统 sources，不下载翻译索引。每个镜像索引最长 120 秒、包下载最长 180 秒，两者均失败则停止。dpkg 安装不设强制终止超时。现有缓存键不变，每次仍刷新签名索引并使用 apt 原生包校验。
- 日志单独记录 APT_INDEX_SECONDS、APT_DOWNLOAD_SECONDS、APT_INSTALL_SECONDS。缓存写入在依赖安装后、内核编译前，后续编译失败不会导致已保存的依赖缓存丢失。
- GitHub 缓存键不可变；同周精确命中若软件源版本变化，apt 仍重新下载所需新包，下一周期刷新缓存。首次需要冷启动；实际节约时间以热缓存构建日志为准。
- 工具链改为固定 SHA256 清单对应的不可变压缩包缓存；每次解压之前重新校验，不缓存解压树、内核输出或 ccache。恢复缓存损坏则重新下载并验证，下载损坏则失败。首次冷热缓存收益仍待真实构建测量。

## 开发构建管理（长期约定）
- 快速检查：代码/文档 push 与 dev PR 触发，不下载完整源码或工具链，不安装 apt 依赖。旧快速任务自动取消。包括上游隔离、shell/Python、单元测试及固定源码的真实 idle hook 预检。
- 开发构建：dev 相关代码变更仍自动触发；Ace 3 Pro 功能分支普通提交仅运行快速检查，只有提交消息显式含 `[build]` 的完整批次才运行完整内核编译。里程碑标签和手动触发不受此限制。不要为每个接口、字段、文档或暂存模型触发全量编译。
- 里程碑构建：优先给已选定的本仓提交创建唯一标签 ace3pro-milestone-<用途>-<短SHA> 并 push 标签（不得移动已发布标签）；如果默认分支支持手动触发，也可以在「Ace 3 Pro / 6.1.157 开发与里程碑构建」手动选择 milestone 和目标分支。main 保持上游原样，当前默认分支没有本仓工作流，因此不依赖手动触发；两种方式均使用固定提交；独立并发组（run_id），不被普通 push 取消，诊断产物保留 30 天（受仓库设置限制），普通构建 7 天。需要长期保存的 ABI 证据另行记录至文档。里程碑仍不是可刷候选包。
- 关键 KABI 调整、工具链变更、首次有效接口、候选版本或缓存冷热对照要保留对照；常规修正不必逐轮完整编译。每次构建以技术目标和固定 SHA 为准。
- 缓存不改变 ABI/CRC 检查。不得删除已用于对照的关键基线；验收后清理无价值临时分支与运行记录，在删除前确认保留的构建产物和日志。不要自动批量删除 Actions 记录。
- 第四轮 48088849926：apt 冷缓存已保存 28 个包（约 50.8 MB）；索引/下载/安装 7/3/8 秒。idle tick 补丁两个上下文失败。改为严格唯一锚点转换，并在下载工具链前对固定源码预检；待下一轮热缓存和编译验证。旧补丁被替换，不放宽匹配或 CRC。

## 原厂结构证据工具
`python wekingchen/tools/stock_btf_report.py boot.img --output ace3pro-stock-layout.json`（本地 boot v3/v4 的 raw/gzip 内核，或输入原始 BTF/解压 Image）。不需要第三方库，不上传镜像；输出仅结构类型信息。候选比较：`python wekingchen/tools/stock_btf_report.py Image --compare-stock ace3pro-stock-layout.json --output layout-diff.json`。LZ4 内核需先本地解压。完整结构和调度语义未经验证前禁止真机刷入；当前详见第十一批记录。

后续真机采集优先 Windows CMD + ADB；二进制使用 su cp 到 /data/local/tmp、adb pull 和两端 SHA256 核对，再删除临时文件。Python 工具仅供开发者离线解析。第十三批记录已补齐九项 system_dlkm 依赖，当前推进原厂 SCX 结构声明及 BTF 直接成员指纹门禁。

## 剩余接口集中开发
第十五轮为静态基线。原厂五类 CPU 掩码、负载/独占/队列许可及 Minidump 已接入实验性实现并通过 CRC/布局；新增原厂队列路由默认关闭，不等同完整 HMBIRD。接下来的重点是内建启停、队列生命周期、WALT/动态配额及实际真机验证；集中开发而非逐符号编译。`staging/` 中部分共享头文件已由批量补丁复制到临时源码，其他模型仍未集成。保持原厂 CRC、结构指纹和运行语义门禁，不因用户要求加速放宽。第三方 LKM 路线仅并行评估，原有自编内核路线及证据完整保留。

原厂执行逻辑证据：`tools/stock_image_symbols.py` 离线检查未修补原厂 boot 或解压 Image，默认要求已采集的BTF指纹与release一致，输出选定调度函数的镜像相对偏移及代码范围。开发者执行；用户无需安装Python，无需重新开机。不要上传APatch修改后的boot。

静态验收证据见 `abi/pjx110-run15-evidence.json`。`symbol_gate` 与 `config_gate` 独立显示，综合 targeted_gate 不放宽。未实现原厂运行行为前，构建成功和 CRC 100% 均不构成刷机许可。

运行阶段：新增独立诊断 native SCX 控制入口（默认不存在/关闭），复用现有 SCX 启停状态机、区分 BPF 与 native owner、检查队列清空。它不是原厂 scx_enable 的完整协议；只用于后续开发验证，不作为用户操作入口。原厂调度策略和真机门禁仍 BLOCKED。

原厂 WALT 负载：已从匹配 Image 确认阈值及 CPU capacity 归一化，并接入实验性 native tick 和队列偏好。仅在明确启用及真实厂商回调注册时采样；隔离掩码/idle mask 修改与完整配额仍未实现，运行门禁保持 BLOCKED。

模块信任链：第十七轮原厂 rfkill/libarc4 签名实际验证揭示候选缺原厂公钥。固定公开证书DER SHA256 57d3a40bdf817c23e966cb734aeef05e6fe95c6951c9ddc5487e88931c8b495e，以正常 SYSTEM_TRUSTED_KEYS 编入，保留签名、MODVERSIONS、GKI保护；`module-trust.json` 检查实际Image证书和保护列表。仅静态诊断，不表示完整签名加载或真机通过。native provider失效时通过原有SCX异步错误退出路径回退。

第十八轮静态基线：16/16 CRC、15610导出、17种既有结构门禁、原厂公开证书实际编入通过；离线再匹配29种直接成员布局（未来构建要求46种），新增完整config指纹。完整模块采集已完成，用户侧统一直接 CMD + ADB 命令；不再使用已删除的采集脚本。开发端 audit_module_inventory.py 严格核对，不将文件名匹配当作模块二进制一致。运行与刷写门禁仍 BLOCKED。

完整模块采集已完成（493/493设备SHA256，合并vendor_boot后636不同模块，626实际加载名称全部覆盖，35119版本依赖零错误，60签名验签通过）；见 `abi/pjx110-full-module-evidence.json`。默认全库审计仍会拦截原厂两个zsmalloc替代提供者，显式 `--loaded-names` 区分已采加载集合。用户只读采集统一使用直接CMD+ADB命令，不要求运行下载脚本。运行门禁不变。

加载权限复审：626实际加载名称的118项namespace和14项unsigned→signed GKI访问均匹配，所有license声明GPL兼容。新增 `tools/audit_module_permissions.py` 离线复验及8775项候选允许表指纹门禁，保持保护策略，不代表实际加载通过。

修复后的第十九轮 48303974715：46/46结构、6048项配置、15610导出及354/8775 GKI表门禁全部通过，九项产物哈希实际验证，仍不是可刷版本。最新任务对象生命周期修复处理 fork OOM、父指针继承、取消锁和最终释放，尚待集中编译及真机压力验证。
