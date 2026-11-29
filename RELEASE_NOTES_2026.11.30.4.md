# Time Library 2026.11.30.4

<p align="center">
  <img src="https://raw.githubusercontent.com/strmforge/time-library/main/assets/brand/time-library-logo-en.png" alt="Time Library" width="200"/>
</p>

A week of running the rebuild on a real NAS, with a real history to organise.
This release makes the server start fast after a restart, lets history
organising carry on by itself, brings back the small desktop icon the earlier
version had, and adds a morning look at what last night did.

**Updating from 2026.11.23.2:** in the admin, click **Update to 2026.11.30.4**
(on **Overview** in 2026.11.23.2; from this version on, on the new **About**
page). No image is pulled; the clients follow by themselves.

## New

- **A small icon on each computer** — the menu bar on macOS, the notification
  area on Windows: what the client is doing, open the admin page, pause and
  resume collecting on that computer (recall goes on), check for missed turns
  now, open the log. It is drawn by the system's own scripting (nothing to
  install), in one colour as the system's icons are; dimmed while paused,
  orange when something is wrong. `tl.py pause` / `resume` do the same, and
  the **Devices** page marks a paused computer.
- **Computers keep their own names.** A computer is shown by the name in its
  own settings, and when it is renamed (on a Mac, often after its first owner)
  the server follows. `tl.py name "<name>"` gives it a name of your own.
- **Last night**, at the top of **Overview**: what was organised, the memories
  it added by kind, what tidying replaced and merged, the checkup, and how
  agents used memory in the last day.
- **Memories narrowed by computer, agent and when it was said**, and each
  memory shows the day it was said.
- **About**: version and updates, language, the admin password and signing out,
  in one place; the sidebar keeps only its entry, marked when a newer version is
  out.

## Fixed

- **History organising no longer waits for a click.** A conversation the model
  would not organise is tried again half an hour later; one that fails three
  times is left out (its words stay searchable) and the rest goes on.
- **Model replies are read whole** even when their quotes hold code blocks:
  such replies were thrown away as unreadable.
- **A fast start after a NAS restart.** Starting no longer reads whole tables,
  and on btrfs the database files are put together again when they have come
  apart (a 1.9 GB database in over 100,000 pieces took minutes to read). From a
  cold disk the server answered after more than ten minutes; now in under a minute.
- **Uploading turns that are already stored** no longer holds everything else
  up.
- The sidebar stays as tall as the window; drop-downs are readable in dark mode.

Details: [CHANGELOG.md](https://github.com/strmforge/time-library/blob/main/CHANGELOG.md).

## Not in this version

The server image is for x86-64 (Intel/AMD) machines; there is no ARM image yet.
The desktop icon is for macOS and Windows (`tl.py status` on Linux). The server
is meant for your home network; do not expose it to the internet as it is.

## 中文

时间图书馆（忆凡尘）重构版在真实 NAS 上跑了一周、整理了真实历史之后的一版：NAS 重启后服务端很快就能用，
历史整理会自己接着跑，旧版那个电脑上的小图标回来了，总览多了「昨夜整理了什么」。

**从 2026.11.23.2 升级：** 在后台点「更新到 2026.11.30.4」（2026.11.23.2 里在「总览」；从这一版起在新的「关于」页）。
不用拉镜像，各电脑的客户端会自己跟上。

### 新增

- **每台电脑一个小图标**：Mac 在菜单栏，Windows 在右下角通知区。看客户端在做什么、打开后台、暂停/继续这台电脑的采集
  （查记忆照常）、立即核对漏收、打开日志。用系统自带的脚本画，不用另装东西；和系统图标一样是单色的，暂停时变暗，
  出问题时变橙。`tl.py pause` / `resume` 效果一样，「设备」页会标出暂停了的电脑。
- **电脑用它自己的名字**：后台显示电脑在系统设置里的名字，电脑改了名（Mac 常常沿用前一位主人的名字，改的人很多），
  后台自动跟上。`tl.py name "名字"` 可以给它起自己的名字。
- **「昨夜整理」**，在总览最上面：整理了多少、新增哪几类记忆、整理记忆时取代和合并了多少、体检结果，
  以及过去一天 agent 用记忆的情况。
- **记忆可按电脑、agent、对话时间筛**，每条记忆显示那句话是哪天说的。
- **「关于」页**：版本与更新、界面语言、管理密码和退出登录集中在一处；侧边栏只留它的入口，有新版时会标出来。

### 修复

- **历史整理不用再手点**：模型没整理成的对话半小时后自动再试，同一段三次都不行就先放过（原话仍能搜到），后面的接着整理。
- **模型回复里的引文带代码块时也能完整读出**：以前这样的回复会被当成看不懂而丢掉。
- **NAS 重启后启动很快**：启动时不再整表读取；btrfs 上数据库文件碎成很多块时会重新整理
  （一个 1.9 GB 的库碎成十万多块，读一遍要好几分钟）。冷盘启动从十多分钟变成一分钟以内。
- **重复上传已存过的对话**不再拖慢其他一切。
- 侧边栏始终和窗口一样高；深色模式下的下拉框能看清了。

### 这一版没有的

服务端镜像只支持 x86-64（Intel/AMD）；还没有 ARM 版。电脑小图标只有 macOS 和 Windows（Linux 用 `tl.py status`）。
服务端为家里局域网设计，不要原样暴露到公网。
