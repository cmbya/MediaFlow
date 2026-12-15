# MediaFlow 0.1.3 · 飞牛 x86 测试版

只下载本人或获授权的作品。服务只在受信任内网使用，HTTP 上的密钥没有传输加密。外网使用需要独立配置 HTTPS 和访问控制。不要把 .env、Cookie、任务库或带签名的分享链接放进公开仓库。

## 手动编译

1. 打开 [Actions → Build MediaFlow](https://github.com/cmbya/MediaFlow/actions/workflows/build.yml)，点击 **Run workflow**，选择 main。
2. 版本号可留空，默认读取 fnos/manifest。升级安装可填写更高的三段式版本号。只影响本次构建，不修改仓库文件。
3. 默认只构建飞牛 FPK。勾选 Docker 后额外生成 linux/amd64 镜像包。
4. main 构建和检查全部通过后，从 [Releases](https://github.com/cmbya/MediaFlow/releases) 直接下载 FPK、SHA256SUMS 和可选的 Docker 镜像 tar.gz。Actions 运行页也保留 Artifacts。镜像可用 docker load -i 文件名.tar.gz 导入。使用导入镜像时将 compose.yaml 的 image 标签改成此次版本，并用 docker compose up -d --no-build 启动。

仅手动触发，发布使用 GitHub 自动提供的令牌。仅 main 发布正式版，标签格式为 v0.1.3。已存在的版本和标签不会覆盖，请填写新的版本号。其他分支仅保留 Artifacts。

## 飞牛安装

在应用中心手动安装从构建产物解压得到的 .fpk。安装时设置 8 至 128 位随机密钥，可用英文、数字、下划线和短横线。程序在 18086 端口启动。在桌面打开 MediaFlow，或在内网打开 http://NAS-IP:18086 。使用安装密钥登录。文件默认写入应用共享目录 mediaflow/downloads，网页底部显示绝对路径。请先检查该共享目录权限。未改动已有 F2Media、ZJJX 或系统代理。

## Docker 方式

与 FPK 二选一。使用源码构建时，将 Actions 下载的 FPK 重命名为 mediaflow.fpk 放在仓库根目录。构建从同目录的 FPK 提取运行包，无需在容器内安装飞牛。仅支持 linux/amd64。先将 .env.example 复制为 .env，设置 MF_TOKEN 为至少 8 位随机英文数字，设置 MEDIA_DIR 为挂载路径。默认示例为 /vol2/1000/图库/短视频，确保文件夹可写。根据需要填写独立的 MF_SHORTCUT、PROXY_INSTAGRAM 和 BARK_URL。使用 docker compose up -d --build 启动，docker compose logs -f 查看日志。容器只挂载 data 和下载目录。宿主端口可通过 HOST_PORT 修改。默认以容器内 root 运行，可按需指定 user 并授权两个目录。修改环境变量后重新创建容器。停止用 docker compose down。

## 使用

- 粘贴整段分享文案或多条链接，点击“解析第一条”检查标题、作者和条数，点击“全部下载”后台排队。最多 30 个链接。失败记录可重新排队。暂停只对等待中的任务有效。单文件上限 4 GiB。
- 一次串行下载一条作品。相同链接沿用任务，不同链接解析出同平台同 ID 时标记重复。按平台、作者、下载日期、标题和 ID 摘要归档。实况保存同编号的图片和视频，不合成 iOS Live Photo。文件通过格式头检查后移出临时目录。断网后对 HTTP 错误重新解析一次，重启未完成作品从头重下。
- 媒体库只展示本应用完成的记录。若浏览器不支持视频编码，可以直接在飞牛共享目录中查看原文件。
- 订阅支持抖音 /user/、快手 /profile/ 和 Instagram /用户名/ 完整主页。添加后约 10 秒内开始首次检查，此后按间隔检查。首轮也会下载，最多处理 12 条可识别链接。国内平台从公开页面找作品链接，可能漏掉动态加载内容或误收推荐作品，尚未验证作者归属，建议先用一个作者测试。Instagram 用 gallery-dl。未提供历史全量抓取。
- 飞牛可在 TRIM_PKGETC 目录创建 PROXY_INSTAGRAM、MF_SHORTCUT、BARK_URL 同名纯文本文件，每个只填对应值，权限 600，重启生效。Bark 填含设备密钥的推送基址，当前仅发送成功通知。

## 设置 → 平台 Cookie

三个平台各自保存和启停。新安装默认关闭。在可信内网或 HTTPS 页面粘贴本人的 Cookie 请求头（name=value; name2=value2），或导入 Netscape cookies.txt，点击「保存并启用」。导入多站点文件时只保留当前平台主域及子域。仅使用本人有权查看和下载的内容。停用会保留配置，清除会移除应用内的保存值。网页、快捷指令和订阅共用这些设置。启用表示已配置，不代表平台已经验证通过。

Instagram 分享链接（/share/、/share/reel/ 等）会先展开为原帖地址。若需要登录，在已登录 Instagram 的浏览器标签页中打开导出插件，选择 Netscape 并点击 Export，只导出当前站点。导入后检查页面是否检测到 sessionid。该检查不会向平台验证登录状态，不要把导出的文件发给他人。已有失败记录可直接点击「重新排队」。

启用 Cookie 时，Instagram 优先用 gallery-dl，抖音和快手优先尝试平台页面；ALLParse 始终匿名。若登录失效，请更新 Cookie 并重新排队失败的任务。已在执行的请求可能继续使用原设置。

应用在数据目录（飞牛 TRIM_PKGVAR，Docker ./data）中加密保存 Cookie。密钥 login.key 位于同一目录，请限制数据目录和备份的访问权限。外部工具运行期间使用权限 600 的临时文件。升级时会尝试导入此前手工放入数据目录的 Instagram.txt、抖音.txt、快手.txt 并启用，原始明文文件仍然保留，确认导入后请自行妥善保管或移除。页面清除不会删除这些用户文件。

## 设置 → 下载目录

- 飞牛可直接使用应用共享目录，或先在应用设置里授权其他文件夹的读写权限，重启 MediaFlow 后点击可用目录，再按需要追加子目录并保存。可填完整授权路径，或相对默认目录的路径。
- Docker 的 MEDIA_DIR 决定宿主机挂载位置。页面内用容器路径，例如 /downloads/短视频。更换宿主机挂载前应保留原文件和路径映射。
- 保存时检查目录能否创建和写入。新启动的任务按新位置保存，不自动搬迁旧文件。媒体库读取原目录需要原授权和挂载仍然有效。

## iPhone 快捷指令

在下载页点击「iPhone 快捷指令 · 获取地址」和「复制地址」。地址格式为 `http://NAS-IP:18086/api/mcp/save?key=独立Key&url=`。登录密码不能作为查询密钥。首次启动自动生成独立 Key，可在页面重置。已有 MF_SHORTCUT 优先使用，需在原配置处修改。升级后原密码保留，可在飞牛应用设置中改为新密码并重启。

1. 获取剪贴板或分享输入，将分享链接或整段文案通过「URL 编码」处理一次。
2. 用「文本」拼接复制的前缀和编码结果，前缀不要编码。
3. 「获取 URL 内容」选择 GET，无需请求头。返回 ok、task_id 和 ids，表示已创建或找到对应任务。重复链接沿用原任务。错误 Key 返回 401，无有效链接返回 400。

查询参数可能进入代理日志，仅在可信内网使用。不要把 Key 放入公开链接。外网建议使用 HTTPS 和以下 POST 方式。

- iPhone 快捷指令使用“获取 URL 内容”，方法 POST，地址 http://NAS-IP:18086/api/v1/parse-and-download 。标头 Authorization 填 Bearer 加一个空格再加独立的 MF_SHORTCUT 密钥，正文选择 JSON，字段 url 传入分享文本。返回 ids 数组说明已排队。该密钥仅允许提交任务。不要把管理员密钥放入快捷指令。

## 源码与构建

源码在压缩包根目录。Linux x86_64、Python 3.12、Node.js 22、npm、fnpack 1.2.3。新建虚拟环境后执行 pip install -r requirements.txt、bash engine-build.sh、python -m unittest、bash package.sh。输出在 build/fnos/mediaflow.fpk。若要用新产物构建镜像，先将 FPK 复制到根目录并命名为 mediaflow.fpk。源代码改动后直接执行 docker compose build 仍使用已有 FPK，必须先重建 FPK。

打包的解析适配器来自 https://github.com/hey-yx/allparse v1.0.4（Apache-2.0），入口 entry.ts 仅注册三个平台，使用 Bun 1.3.10 x64 baseline 和 impit 0.14.10，不启动第三方管理面板。参考 https://github.com/coflyn/Mori 的多字段页面提取思路，未接入第三方解析站。网页使用本地 Vue 3.5.47。备用工具 https://github.com/mikf/gallery-dl 1.32.22、https://github.com/yt-dlp/yt-dlp 2026.12.12。许可文件见 engine 和 web。对外再分发前需核对组件及对应源码提供义务。

## 已测范围

通过 19 项应用测试和 70 项上游解析器离线测试。Linux 模拟飞牛环境完成 FPK 解包、启停、登录和移动端布局检查。经测试环境网络代理读取过一个抖音视频及一个 Instagram 轮播帖首图的文件头。两个快手公开样例返回审核中，未确认成功下载。未在真实飞牛硬件、Docker 或 GitHub Actions 完成验收。未验证真实账户登录下载。当前未实现代理设置页、下载中断点续传和完整历史归档。没有默认启用公共解析 API。
