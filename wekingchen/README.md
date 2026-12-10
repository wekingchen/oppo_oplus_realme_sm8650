# Ace 3 Pro / SM8650 OKI 独立维护
## 不可违反的上游隔离原则
- main 仅跟踪 cctv18/oppo_oplus_realme_sm8650 的 main；不直接修改、删除、重命名上游任何已有文件。
- dev 只通过新增 wekingchen/ 和 .github/workflows/wekingchen-*.yml 文件扩展；补丁只作用于 CI 临时内核源码，不改仓库上游文件。
- 上游同步使用快进 main，再合并 main 到 dev；若上游新增路径与本地路径冲突，停止并人工迁移自有文件，禁止覆盖上游。同步后运行隔离门禁。
- PR #85 不整体合入：仅提取与 6.1.157 启动及容器有关的改动；保留来源和固定版本。
- 禁止为了通过门禁禁用 MODVERSIONS、强制加载厂商模块或跳过必要补丁；不得把编译成功称为真机稳定。
## 当前状态（2026-12-10）
**PJX110 ColorOS 16.0.5.1301(CN01) / Run31 + APatch / r4 完整封装安装：本机持久启动验收通过。** 仅对此已验证设备、固件、A槽和APatch版本记录限定 LKG，详见 [LKG 清单](lkg/pjx110-1301-run31.json) 和 [完整适配记录](PJX110-16.0.5.1301.md) 第七十五批。原通用诊断门禁保持不变。

| 项目 | 已验证结果 |
|---|---|
| 内核原始构建 | Run 48477676399，源提交 4d021628，Image SHA256 见 LKG 清单 |
| 机型与版本 | PJX110 / 16.0.5.1301(CN01) / Android 16 / 6.1.157 |
| 实机安装 | r4 AnyKernel3，完整 192 MiB 本地 APatch 镜像，不再清除 AVB 尾部 |
| 运行 | 正常持久启动、Root、DroidSpaces 检查正常，重启后 boot_a 与本地镜像哈希一致 |
| 静态检查 | 15610 原有导出保持一致，新增 6 项；16/16 CRC、46/46 结构、6/6 偏移检查通过 |
| 未专项验证 | 实际容器负载、CPU/PID 限额执行、长期运行、原厂 HMBIRD 完整运行语义 |

### 维护及安装入口
- 仅保留 r4 完整封装安装路线；旧 r1/r2/r3 写入方案已撤回，不可使用。原厂 boot_a 恢复备份及已验证私人 APatch 镜像必须由用户本地保存，不上传仓库或 Action。
- 当前 r4 安装器仅接受本机已验证完整封装及三行本地哈希清单，不能直接刷原始 Image。离线封装工具保留已存在的 AVB 元数据，不声称 OEM 签名认证。
- r4 ZIP 本身不包含内核。手机 Download 中必须同时存在 `boot-run31-apatch-envelope-HOLD.img` 和 `run31-envelope-install-sha256.txt`，清单依次记录原厂 APatch 恢复镜像、完整封装镜像、紧凑 APatch 镜像的 SHA256；仅在原厂 APatch 内核运行、当前 boot_a 与原厂恢复备份一致、机型/OTA/A槽匹配时使用 Kernel Flasher 选择 ZIP。已经运行 Run31 时无需重刷，安装器会拒绝不匹配的原厂基线。电脑保留三份本地镜像、清单和报告，私人镜像不上传。
- Release 草稿归档地址：https://github.com/wekingchen/oppo_oplus_realme_sm8650/releases/tag/untagged-4b70549e67a58030c3ba 。直接下载附件的 SHA256 必须与 LKG 清单中 installer.zip_sha256 相同；不把仅含安装脚本的 ZIP 描述为独立内核刷机包。
- 新 OTA 必须重新采集和审核 ABI/配置/镜像结构，不能复用旧固件的 boot 模板或假设原有 LKG 通用。
- LKG 草稿归档固定原构建及安装器产物，避免 Actions 到期后丢失；不公开私人镜像。普通构建仍输出诊断产物。
- 如需排查，Windows CMD 使用 adb shell getprop sys.boot_completed、adb shell getprop ro.boot.slot_suffix、adb shell cat /proc/version、adb shell su -c id、adb shell "su -c 'sha256sum /dev/block/by-name/boot_a'"。仅向维护者提交非敏感结果。
- 已验证内核使用 SLIM，原厂 HMBIRD 源码未完整取得；默认不启用实验性 native DSQ 路由。不得放宽 MODVERSIONS、模块签名或 GKI 保护。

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
