# Ace 3 Pro / SM8650 OKI 独立维护
## 不可违反的上游隔离原则
- main 仅跟踪 cctv18/oppo_oplus_realme_sm8650 的 main；不直接修改、删除、重命名上游任何已有文件。
- dev 只通过新增 wekingchen/ 和 .github/workflows/wekingchen-*.yml 文件扩展；补丁只作用于 CI 临时内核源码，不改仓库上游文件。
- 上游同步使用快进 main，再合并 main 到 dev；若上游新增路径与本地路径冲突，停止并人工迁移自有文件，禁止覆盖上游。同步后运行隔离门禁。
- PR #85 不整体合入：仅提取与 6.1.157 启动及容器有关的改动；保留来源和固定版本。
- 禁止为了通过门禁禁用 MODVERSIONS、强制加载厂商模块或跳过必要补丁；不得把编译成功称为真机稳定。
## 当前状态（2026-12-10）
**PJX110 ColorOS 16.0.5.1301(CN01) / Run31 + APatch / SingleZIP v4 PERSONAL：本机单 ZIP 持久安装及自动备份验收通过。** 仅对此已验证设备、固件、A槽和APatch版本记录限定 LKG，详见 [LKG 清单](lkg/pjx110-1301-run31.json) 和 [完整适配记录](PJX110-16.0.5.1301.md) 第七十五、八十三批；[单 ZIP 安装验收](lkg/pjx110-1301-run31-singlezip-v4.json)。原通用诊断门禁保持不变。

| 项目 | 已验证结果 |
|---|---|
| 内核原始构建 | Run 48477676399，源提交 4d021628，Image SHA256 见 LKG 清单 |
| 机型与版本 | PJX110 / 16.0.5.1301(CN01) / Android 16 / 6.1.157 |
| 实机安装 | SingleZIP v4 PERSONAL，自动修补及完整 192 MiB 封装、备份、校验；r4 为备用方案 |
| 运行 | 正常持久启动、Root、DroidSpaces 检查正常，重启后 boot_a 与本地镜像哈希一致 |
| 静态检查 | 15610 原有导出保持一致，新增 6 项；16/16 CRC、46/46 结构、6/6 偏移检查通过 |
| 未专项验证 | 实际容器负载、CPU/PID 限额执行、长期运行、原厂 HMBIRD 完整运行语义 |

### 维护及安装入口
- 日常首选：本机已有符合历史原厂基线的 APatch Root → Kernel Flasher 选择 PJX110-1301-Run31-SingleZIP-v4-PERSONAL.zip → INSTALL PASS 且完整分区哈希正确后正常重启。无需额外镜像、清单或首次登记。已安装 Run31 时只核验、不重复写入。
- v4 PERSONAL 内含原始 Run31 Image 和本机两份已验收完整分区哈希，使用手机上 APatch 11307 / KP 0.14.0 自动修补与重封装。仅限 PJX110 16.0.5.1301(CN01) A槽；不匹配的原厂boot、生成镜像、OTA或Root环境一律拒绝。不能保证不同配置或重置后的重新修补仍匹配。
- 自动原厂备份位于 `/data/adb/pjx110-run31-singlezip-v4/original-boot.img`，实机核验与PC原厂APatch恢复镜像一致。手机无法正常启动时仍须独立PC恢复备份；不要删除它。
- 已验收个人ZIP由用户保存在本地及未发布的LKG Release草稿；禁止公开发布该草稿，禁止将私人分区哈希或个人Root镜像提交Git或上传Actions。仓库构建仅提供无私有哈希的 TEMPLATE，不能直接刷入。维护源码见 installer/run31-singlezip-v4.sh。
- 备用 r4 路线保留：r4 ZIP 本身不含内核，须与 `boot-run31-apatch-envelope-HOLD.img`、`run31-envelope-install-sha256.txt` 同放Download。Release 草稿归档：https://github.com/wekingchen/oppo_oplus_realme_sm8650/releases/tag/untagged-7b68bc0815fb8d57700a 。原归档校验清单保持不变。旧零填充r1/r2/r3及SingleZIP v1/v2/v3不再作为当前安装方案。
- 新 OTA 必须重新采集和审核 ABI/配置/镜像结构，不能复用旧固件的 boot 模板或假设原有 LKG 通用。
- LKG 草稿归档固定原构建及安装器产物，避免 Actions 到期后丢失；不公开私人镜像。普通构建仍输出诊断产物。
- 如需排查，Windows CMD 使用 adb shell getprop sys.boot_completed、adb shell getprop ro.boot.slot_suffix、adb shell cat /proc/version、adb shell su -c id、adb shell "su -c 'sha256sum /dev/block/by-name/boot_a'"。仅向维护者提交非敏感结果。
- 已验证内核使用 SLIM，原厂 HMBIRD 源码未完整取得；默认不启用实验性 native DSQ 路由。不得放宽 MODVERSIONS、模块签名或 GKI 保护。

## 后续维护计划（本轮不开发）
- APatch/KernelPatch升级：区分仅管理器APK升级与内核修补升级；升级前保存已验收boot及恢复镜像，检查官方版本变更及当前Run31兼容性。升级后核对实际内核身份、Root、DroidSpaces及完整分区，必要时独立更新安装基线；不因版本号变化直接放宽v4门禁。
- ColorOS OTA：重启前在APatch修补非活动槽前保存该槽原始镜像及元数据；APatch安装到未使用槽后重启，确认实际活动槽、OTA、Root。重新采集boot/必要镜像、配置、BTF、ABI、厂商模块及镜像封装证据，确定是否可复用旧内核；不能仅凭uname判断兼容。旧v4禁止跨OTA或槽位使用。
- 下一阶段拟设计独立一加OTA助手及A/B槽自动识别、版本化本地基线、ABI/KMI差异分析、候选构建及LKG晋升。参考小米17 Pro OTA V2工作流经验，但不直接套用其设备专用逻辑；先只读诊断再受控写入。重大厂商调度/模块/启动链变化仍可能需要人工适配。
- 当前开发已完成，本阶段冻结Run31和SingleZIP v4，不触发新的内核适配或手机刷写实验。

## 来源
- https://github.com/cctv18/oppo_oplus_realme_sm8650/pull/85 @ 84338c35b25d6d4c639d0343f3b6d84a1e20a9a5
- https://github.com/ravindu644/Droidspaces-OSS/blob/main/Documentation/zh-CN/Kernel-Configuration.md
- 固定依赖见 build.sh。原始编译产物仍为诊断用途；限定真机 LKG 见上文。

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

## 历史技术证据
原厂 BTF、模块信任、ABI 和调度移植各阶段的完整证据与历史限制，统一见 [适配记录](PJX110-16.0.5.1301.md)。历史条目是当时的诊断结论，不代表当前 LKG 状态。
