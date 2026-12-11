# Penna Tag 补全

[English](README.en.md)

[Penna 羽毛笔](https://github.com/storyAura/Penna) 的插件:在工作区的成稿和 Agent 对话框里打字时,弹出 Danbooru 通用标签、角色和画师的补全。

## 功能

* **三类数据分开选**:通用标签、角色、画师各有开关,开着哪类才下载哪类(数据来自 Hugging Face 上的 [StoryAura/Danbooru-Dataset-csv](https://huggingface.co/datasets/StoryAura/Danbooru-Dataset-csv))。
* **中文、英文、别名都能唤出**:输入「初音」「長髪」「long ha」都能找到对应的标签,候选按作品数排序,旁边写着中文名和作品。
* **写法可设置**:下划线写成空格、括号前加 `\`、后面接逗号、画师前缀(如 `artist:`)。
* **只在需要的地方出现**:成稿、对话框可以分别开关;按 Tab 写入,用 ↑↓ 挑过之后 Enter 也能写入,Esc 收起。
* **按作品数筛选**:少于设定张数的标签不列出。

## 安装

1. 在 Penna 里打开「设置 → 实验性功能 → 插件」。
2. 点「从 GitHub 安装」填本仓库地址,或下载 Release 里的 zip 点「安装插件」,或把文件夹拖进去。
3. 插件卡片里勾选要用的几类,数据自动下载;点「检测」查看下载和载入的进度。

需要 Python 3.9 以上(只用标准库)。

## 自检

```bash
python server/check.py
```

## 许可

MIT
