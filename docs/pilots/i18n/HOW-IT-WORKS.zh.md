Translated from HOW-IT-WORKS.md at commit `b2126d0`

# 工作原理：从无人机摄像头到眼镜屏幕

面向飞手的各模式图解。在 DJI Goggles 3 上观看模拟无人机画面有两种方式，使用哪一种取决于你眼镜的固件
版本。下面每个方框和箭头都能在仓库的页面中找到出处，链接列在每张图下方。

## 固件 01.00.1400 上的临时模式（“Try it”，试一试）：从 Windows 电脑启动

```mermaid
flowchart LR
    CAM["模拟无人机摄像头"] --> VTX["无人机上的视频发射机"]
    VTX -->|"5.8 GHz FM 视频"| RADIO
    subgraph PC["Windows 电脑，眼镜通过 USB 线连接"]
        SCRIPT["在 Git Bash 中运行 analog_v04.sh start，<br/>并指定你的频率"]
        GGL["Shramko Goggles Link 安装程序"]
        SCRIPT -->|"仅当它的<br/>SHA-256 是已知哈希值时才运行它"| GGL
    end
    subgraph GOG["DJI Goggles 3，固件 01.00.1400"]
        RADIO["眼镜自带的无线电，<br/>带有无线电钩子"]
        DEC["彩色解码器"]
        WR["显示写入器"]
        SCREEN["眼镜屏幕"]
        RADIO --> DEC
        DEC --> WR
        WR --> SCREEN
    end
    GGL -.->|"开启服务模式"| GOG
    SCRIPT -.->|"启动它，然后停止它并恢复<br/>DJI 的无线电和屏幕"| GOG
```

- 无人机的摄像头和视频发射机发送普通的 5.8 GHz FM 视频。不需要接收模块，也不用焊接任何东西：
  眼镜自带的无线电会接收它。
- 你在 Windows 电脑上启动一个脚本。它只为了开启服务模式而运行 Shramko Goggles Link 安装程序，
  并且只有当该安装程序的 SHA-256 是已知哈希值时才会运行。然后，它会在你指定的时长内
  （`--seconds`，最多 3600）在眼镜上运行引擎。
- 引擎由无线电钩子、彩色解码器和显示写入器组成，来自 Zuim 的 tinkerglass。
- 时间到时，或者你按下 Ctrl+C，脚本会把 DJI 的无线电固件和屏幕恢复原状，并打印
  `RESTORED`。它所做的任何改动都不会在关机后保留。
- 它只能在 01.00.1400 上运行，而且需要由你提供发射机的频率。
- 模拟模式运行时，不要双击眼镜。
- v0.4.1-alpha 是预发布版本：它改动过的启动器尚未在眼镜上运行过。

**内容来源：**
[README：两种模式](../../../README.md#two-modes) ·
[README：下载](../../../README.md#download) ·
[README：简短而诚实的版本](../../../README.md#the-short-honest-version) ·
[v0.4.1-alpha 的发布 README](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) ·
[docs/STATUS.md（v0.4.1 的启动器改动尚未在眼镜上运行过）](../../STATUS.md) ·
[docs/ARCHITECTURE.md（信号：5.8 GHz FM 视频，NTSC）](../../ARCHITECTURE.md)

## 固件 01.00.1600 上的永久模式（“Keep it”，保留它）：在眼镜自己的菜单中选择 ANALOG（模拟）

```mermaid
flowchart LR
    CAM["模拟无人机摄像头"] --> VTX["无人机上的视频发射机"]
    VTX -->|"5.8 GHz FM 视频"| RADIO
    subgraph GOG["DJI Goggles 3，固件 01.00.1600：<br/>安装后，不再需要电脑"]
        MENU["Select Aircraft（选择飞行器）列表：<br/>Status > Switch（状态 > 切换）"]
        RADIO["眼镜自带的无线电"]
        TG["带模拟改装的 tinkerglass"]
        SCREEN["眼镜屏幕"]
        O4["DJI 数字链路"]
        MENU -->|"ANALOG，然后选择频段和频道"| TG
        MENU -.->|"或选择你的 O4"| O4
        RADIO --> TG
        TG --> SCREEN
    end
    subgraph SETUP["永久模式：从电脑设置一次"]
        CMD["analog_menu.ps1 install"]
        GGL["Shramko Goggles Link 安装程序：<br/>开启服务模式"]
        CMD -->|"如果眼镜没有 adb，就运行它"| GGL
    end
    CMD -.->|"安装 tinkerglass"| GOG
```

- 在永久模式下，你只需用电脑安装一次。每次开机后，眼镜上都没有 adb，因此脚本会运行
  Shramko Goggles Link 安装程序来开启服务模式。随后，`install` 会把 Zuim 的 tinkerglass
  以及 MacieGx 为其制作的模拟改装组件安装到眼镜中。
- 之后就不再需要电脑。ANALOG 是眼镜的 *Select Aircraft*（选择飞行器）列表（*Status > Switch*，状态 > 切换）
  中多出来的一个“飞行器”。选择 ANALOG，再选择你摄像头的频段和频道。
- 要回到 DJI 数字链路，请在同一列表中选择你的 O4。
- 已安装的内容会在关机后保留；`remove` 会将其全部移除。
- 如果你不想留下任何东西，01.00.1600 上也有临时模式（“Try it”，试一试）：`try` 只会把同一个 ANALOG
  条目放进眼镜的内存里，直到你关机为止。`try` 需要从电脑运行；关机后，它没有任何部分会继续运行或自行启动，
  所以每次开机后都要再次从电脑运行 `try`。
- 它适用于 01.00.1600。不要为此更新固件：如果你的固件是 01.00.1400，请使用上面的模式。

**内容来源：**
[README：两种模式](../../../README.md#two-modes) ·
[README：下载](../../../README.md#download) ·
[README：从这里开始](../../../README.md#start-here-even-if-you-cant-code) ·
[README：简短而诚实的版本](../../../README.md#the-short-honest-version) ·
[v0.5.0-alpha 的发布 README](../../../release/v0.5/README.md) ·
[v0.5.4-alpha 的发布 README](../../../release/v0.5.4/README.md) ·
[docs/ARCHITECTURE.md（信号：5.8 GHz FM 视频，NTSC）](../../ARCHITECTURE.md)

## 两种模式相同的地方

- 眼镜自带的无线电会接收模拟无人机信号，不需要额外的接收机。
- 引擎来自 Zuim 的 tinkerglass。
- 请先关闭 DJI Assistant 2，绝不要在眼镜更新固件时启动模拟模式。

**内容来源：**
[README：下载](../../../README.md#download) ·
[README：从这里开始](../../../README.md#start-here-even-if-you-cant-code) ·
[v0.4.1-alpha 的发布 README](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) ·
[v0.5.0-alpha 的发布 README](../../../release/v0.5/README.md)
