<p align="center">
  <img src="assets/icons/PourTask-256.png" width="96" alt="PourTask 图标">
</p>

<h1 align="center">PourTask</h1>

<p align="center">
  Windows 本地名单管理工具 · <a href="README.md">English</a>
</p>

![名单中的 Enroll 和 Exit 两个步骤](docs/images/pourtask-main.png)

输入一次姓名，分别在办完 **Enroll** 和 **Exit** 时打勾。PourTask 会记下每一步的日期，即使两个步骤相隔几个月，也能在同一条记录里查看。使用 PourAgenda 的用户还可以单独查看近期预约。

## 下载 v2.0.0

- [Windows 安装包](https://github.com/pour-soi/PourTask/releases/download/v2.0.0/PourTask-v2.0.0-Windows-Setup.exe) 安装后可从开始菜单打开。
- [便携 ZIP](https://github.com/pour-soi/PourTask/releases/download/v2.0.0/PourTask-v2.0.0-Windows.zip) 解压后运行 `PourTask.exe`，请保留旁边的 `_internal` 文件夹。

[发布页](https://github.com/pour-soi/PourTask/releases/tag/v2.0.0)提供版本说明和校验文件。对于未签名的安装包，Windows 可能显示未知发布者提示。

**从 v1 升级前**，请在旧版打开 **Settings → Local Data → Export Backup**，单独保存一份备份。首次运行 v2 会升级本地数据库，旧版无法打开升级后的数据库。旧任务和完成历史可以在 **Settings → Local Data → Previous tasks** 查看。

## 管理名单

1. 在 **Tasks** 输入姓名并按回车。重名的两个人各有一条记录。点击姓名可以改名或删除。
2. 勾选 **Enroll** 后，这个人会排到等待 **Exit** 的名单中。尚未 Enroll 的人排在前面，同一阶段按添加顺序显示。
3. 勾选 **Exit** 后，记录移入主窗口底部的 **Completed**。如果误勾，展开 Completed 并取消 Exit 即可恢复。

## 桌面小组件

<p align="center">
  <img src="docs/images/pourtask-widget.png" width="390" alt="桌面小组件，上方是名单，下方是预约">
</p>

在 **Settings → Desktop Widget** 开启小组件。上半部分显示未完成的名单，可以直接勾选 Enroll 和 Exit。下半部分显示预约。两个区域各显示最多五条，可以分别滚动。

## 查看 PourAgenda 预约

![按时间排列的预约](docs/images/pourtask-appointments.png)

在 **Settings → PourAgenda Sync** 粘贴由 PourAgenda 单独签发的个人只读凭据，点击 **Connect**。启用自动同步后，应用启动时和运行期间每五分钟刷新一次。**Appointments** 按时间显示正在进行和即将开始的预约，鼠标悬停可查看时间。当前接口不提供私人备注。

每个本地数据库请始终连接同一个 PourAgenda 账号。更换凭据、断开连接及同步规则见[使用说明](docs/POURAGENDA-SYNC.md)。

## 本地数据与隐私

两个版本都使用当前 Windows 用户的 `%LOCALAPPDATA%\PourTask` 目录。名单可离线使用，无需账号。断网时仍可查看上次同步的预约。本地修改不会回传到 PourAgenda。应用不收集遥测，也不会自动上传日志。

备份可能包含姓名和预约内容，请妥善保管。个人凭据由 Windows 单独保护，不写入数据库和备份。

## 开发与许可

开发需要 Python 3.12 或更高版本。参见[源码运行与测试说明](README.md#technology)。Windows 打包脚本为 `scripts\build_windows.ps1`。

本项目采用 [MIT 许可](LICENSE)。
