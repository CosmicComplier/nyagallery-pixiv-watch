# NyaGallery Pixiv Watch

[English](README.en.md) · [发布版本](https://github.com/CosmicComplier/nyagallery-pixiv-watch/releases) · [更新记录](CHANGELOG.md)

为自托管的 [NyaGallery](https://github.com/NayaCcR/NyaGallery) 定期归档 Pixiv 插画收藏。可以追踪自己的私人收藏、公开收藏，或按多个 UID 追踪公开收藏。新作品私密入库，取消收藏后保留已归档的文件。

首次运行会检查全部收藏。日常默认每 24 小时读取每个收藏夹的前 2 页，每页 48 件。如果还没看到上次首页的作品，继续向后翻页。每 7 天全量核对一次，补查旧作品缺页和恢复可访问的收藏。

## 适用环境

- Linux、systemd、Python 3.11 以上、FFmpeg。使用 NyaGallery 服务账号执行安装程序。自动配置系统服务需要 sudo。
- 适配 **NyaGallery v1.1.0** 官方发行包、SQLite 和本地原图存储。图库工作目录下需要 `config.yaml`、`storage/nyagallery-v2.db`、`storage/plugins`、`sdk/python`、`plugins/pixiv-scraper/main.py`。发行包里的 SDK 和插件目录可以用符号链接指向实际位置。
- 在管理后台完成 Python 运行时配置。先确认官方 Pixiv 插件可以正常工作。
- 安装程序使用标准目录布局。服务账号和路径请使用字母、数字、下划线、点、加号或连字符。单机支持一个实例。

## 安装

下载并解压发行包，在项目根目录执行以下命令。将 `/srv/nyagallery` 换成包含 `config.yaml` 的目录。程序会从图库根目录或其 `nyagallery-*` 子目录寻找可执行文件。多个版本并存时用 `--binary` 显式指定路径。

```sh
python3 deploy/manage.py check --root /srv/nyagallery
python3 deploy/manage.py install --root /srv/nyagallery
```

如果需要在插件卡片显示「立即同步」和结果统计，安装时加入 `--panel`，填写本机可信的图库地址。

```sh
python3 deploy/manage.py install --root /srv/nyagallery --panel http://127.0.0.1:8081
```

按钮是可选的版本适配，依赖官方 v1.1.0 发行包的前端文件哈希和组件结构。安装程序读取当前站点静态资源，在 `web/out` 生成外部前端。请使用默认 Web 根目录。检测到自定义前端时程序会停止，明确传入 `--replace-panel` 才会备份并替换。升级 NyaGallery 前先移走这个外部前端，确认兼容后再安装按钮。

## 使用

在「管理后台 → 插件」点击「热扫描插件目录」，刷新网页。找到「Pixiv 收藏追踪」，点击「配置凭据」，加密保存后启用。约 5 分钟内启动首次检查。安装了可选面板的管理员可点击「配置凭据」左侧的「立即同步」。运行期间按钮锁定，进度和结果显示在卡片内。

| 范围 | UID | PHPSESSID |
| --- | --- | --- |
| 公开收藏 · 仅使用 UID | 必填，可用逗号分隔 | 忽略已存凭据 |
| 公开收藏 · 使用我的登录状态 | 多个目标 UID 或留空查询本人 | 本人会话 |
| 私人收藏 | 留空自动识别本人 | 本人会话 |
| 私人和公开收藏 | 留空自动识别本人 | 本人会话 |

- 匿名请求可能收到 HTTP 400 或 401。登录模式只需填本人 PHPSESSID 的值。使用可信连接保存凭据，避免在日志、截图或 Issue 中粘贴 Cookie。NyaGallery 会保留留空的已存密钥。
- 代理填写服务端可用的 HTTP 代理地址，直连时留空。检查间隔至少 1 小时。日常检查页数填 0 表示每次全量核对。重新保存配置会触发全量核对。
- 增量统计只覆盖本轮读到的作品。分批任务从上次断点继续，手动检查会连续完成当前轮次。成功的手动检查会保留仍在未来的计划时间。若收藏在翻页时发生变化，后续核对会补查。
- 依据作品编号、页码、文件大小和回收站状态跳过已处理页面。Pixiv 动图按一个 ZIP 归档。预览图由图库 CLI 生成。图库管理员可以查看私密作品。
- 本项目使用 Pixiv 网页接口，接口和访问条件可能变化。请遵守平台规则、作者授权和适用的使用限制。只归档你有权访问和保存的内容。

## 维护

```sh
systemctl status pixiv-watch.timer pixiv-watch.path
journalctl -u pixiv-watch.service -n 30 --no-pager
```

每批最多读取 30 页或尝试导入 12 件作品。定时器每约 5 分钟检查一次到期状态。收藏页读取失败会保留断点，按 5 到 60 分钟退避。更新登录凭据后保存并重试。已删除、受限或不再可见的作品可能无法归档。

升级时使用新版本重复安装命令。管理器会在 `.pixiv-watch-backups` 生成快照并打印名称。回滚恢复代码、当次涉及的前端及服务文件，当前配置和进度保存在图库及 `storage/.pixiv-watch`。卸载前先在面板停用插件。所有操作后请热扫描并刷新页面。

```sh
python3 deploy/manage.py rollback --root /srv/nyagallery --backup snapshot-NAME
python3 deploy/manage.py uninstall --root /srv/nyagallery
```

自行管理系统服务时可使用 `--files-only`，安装时渲染的服务文件在快照的 `rendered` 目录下。恢复快照时使用同样的选项。运行目录、快照和数据库属于私人数据，请与源码分开保管。

## 开发

```sh
PYTHONPATH=plugin:/srv/nyagallery/sdk/python python3 -m unittest discover -s tests -v
node --check integrations/sync-button.js
```

测试用临时数据库和模拟响应，覆盖凭据范围、分页、缺页修复、任务互斥、故障重试和安装生命周期。上游 SDK 与抓取插件的内部接口适配集中在 `plugin/watch/compat.py`。

[MIT License](LICENSE) · [第三方声明](THIRD_PARTY.md)
