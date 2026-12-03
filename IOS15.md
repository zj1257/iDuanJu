# iDuanJu / i短剧 — iOS 15 适配源码

基于 `my-name-is-alan/iDuanJu` 的 `b379a775b97609256ed72b847a7357b05d3e6bef`（v1.0.11，build 12）。此改版只动 iOS 主程序、测试和构建配置，不改 Android 或桌面端，也不改上游 IPA。

## 构建未签名 IPA

需要 **macOS、Xcode 26.3 和 XcodeGen**。目标是让 App 在 **iOS / iPadOS 15.0** 上运行，不是用老版本 Xcode 编译。依赖下载需要网络。

### GitHub Actions（没有 Mac 时推荐）

1. Fork 原仓库，把兼容改动提交到自己的分支。也可在 ZIP 解压后的根目录直接建立自己的仓库；提交时保留隐藏目录 `.github`。
2. 在自己的仓库启用 Actions，打开 **iOS 15 compatibility IPA**，选择兼容分支后点 **Run workflow**。GitHub 要求工作流文件先存在于该仓库的默认分支，页面上才会出现手动运行入口。
3. 构建成功后，在该次运行的 Artifacts 下载 **iDuanJu-ios15-unsigned**，内含 `STV-ios15-compat-unsigned.ipa` 和最低系统检查报告。失败时看 **iDuanJu-ios15-build-logs** 或 Actions 日志。
4. IPA 需用适用于你设备和系统版本的签名／侧载方式安装。不能把原版 IPA 改个 `Info.plist` 当作此改版。

### 已弃用路径：构建开关

`PACKAGE_SKIP_AUTO_EMBEDDING_STATIC_BINARY_FRAMEWORKS = YES`（Swift Build 源码实现，未见于 Apple 公开 Build Settings Reference）可让 Xcode 26.3 不自动嵌入 Swift Package 静态二进制 framework，从源头避免这 27 个空壳；但它不是“仅跳过无资源框架”的开关，若将来 MPVKit 或其他静态包 framework 需要随包资源就会漏嵌，且非 Apple 官方文档化选项。当前采用上面的日志证据 + 二进制判定的清理方式，而不是依赖这个开关。`REMOVE_STATIC_EXECUTABLES_FROM_EMBEDDED_BUNDLES=NO` 会把静态归档留在包内，`ASSETCATALOG_COMPILER_SKIP_APP_STORE_DEPLOYMENT=YES` 只是不注入空壳但仍复制无可执行文件的框架——都不是解法。

### 在 Mac 上构建

在解压后的源码根目录执行：

```bash
brew install xcodegen
STV_BUILD_SIMULATOR=0 STV_RUN_TESTS=0 STV_PKG_NAME=ios15-compat \
  bash scripts/package.sh "$PWD/dist"
python3 scripts/verify-ios15-ipa.py dist/STV-ios15-compat-unsigned.ipa
```

只有 `STV_PKG_NAME=ios15-compat` 会触发 `scripts/prune-ios15-mpv-stubs.py`：它核对本次 `ios.log` 里 Xcode 的静态链接和空框架注入证据、检查每个 arm64 占位 dylib 确实无代码／无导出／无真实依赖，并确认 27 个 MPVKit 1.0.0 原始输入是纯静态归档、无资源目录、无运行时引用后，才删除暂存 IPA 副本里这些 `iOS 100.0` 空壳。MPV 的真实解码代码已被静态链接进主程序，TDLib、Python、资源和构建产物不受影响；任何证据缺失都会中止打包，日志见 `logs/ios15-stub-cleanup.log`。

有原仓库副本时也可使用 `.patch`，先切到提交 `b379a775` 建新分支，再运行 `git apply --check /path/to/iDuanJu-v1.0.11-ios15.patch`，通过后运行 `git apply /path/to/iDuanJu-v1.0.11-ios15.patch`。ZIP 本身已应用补丁，不用再执行 `git apply`。

## 兼容差异

- iOS 15 使用 NavigationBackport、UIKit 分享面板、旧版滚动布局／TextKit 1、回调桥接的视频预览帧及可取消纳秒计时。部分 SF Symbols 和动画在老系统上可能与新版不同。
- iOS 15 的自定义高度工作表降级为系统中／大档，播放器底部系统手势条由系统管理。需要在真机验证返回手势、选集、分享及播放器横竖屏切换。
- 保留 AVPlayer、MPV、TDLib、QuickJS 和可选 Python。MPVKit 固定为 `1.0.0`；Python 的下载／嵌入仍走原构建脚本。`IDJ_PYTHON=0` 可打不含 Python 的包，此时不能运行 TVBox Python 源。

## 验证状态

已过源码检查、Swift 语法对照和配置检查。已抽查 Python b18 的 iOS arm64 库及扩展（Mach-O 下限 13.0），Libmpv 1.0.0 和 MoltenVK 1.4.2（均为 15.0）。这不等于所有依赖都已验证。**交付物是源码，不含 IPA；没有运行 Xcode 构建，也没有真机验证。**

首次 Actions 编译通过但 IPA 校验失败：Xcode 26.3 给 27 个 MPVKit 静态框架生成 `iOS 100.0` 空占位 dylib。现已在 iOS 15 专用打包路径中回放该日志证据、验证空壳与静态输入后再删除（真实版上游 IPA 与合成 IPA 的离线回放均通过；Python/扩展在真机构建中会按部署目标写成 15.0）。最终仍以 Actions 全绿和 iOS 15 真机验证为准。

建议验收：先确认打包通过最低系统检查，再用 iOS 15 真机实测冷启动、首页→详情→播放→返回、弹窗和横屏、AVPlayer 与 MPV 各一个本地样本；按需再验小说、漫画、Telegram、TVBox 和 Python。iOS 16 以上也宜复测基础导航。
