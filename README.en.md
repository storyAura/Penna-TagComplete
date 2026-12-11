# Penna Tag Complete

[简体中文](README.md)

A plugin for [Penna](https://github.com/storyAura/Penna): completes Danbooru general tags, characters and artists while you type in the draft editor and the Agent chat box.

## Features

* **Pick your sources**: general tags, characters and artists each have a switch; only the enabled ones are downloaded (data from [StoryAura/Danbooru-Dataset-csv](https://huggingface.co/datasets/StoryAura/Danbooru-Dataset-csv) on Hugging Face).
* **Chinese, English and aliases**: typing 初音, 長髪 or "long ha" finds the tag; candidates are sorted by post count with their translated name and series alongside.
* **Configurable output**: underscores as spaces, escaped brackets, trailing comma, artist prefix (such as `artist:`).
* **Where you want it**: the draft and the chat box can be switched separately; Tab inserts, Enter inserts after choosing with ↑↓, Esc closes.
* **Post count filter**: tags below the set count are left out.

## Install

1. In Penna, open Settings → Experimental → Plugins.
2. Install from GitHub with this repository's address, install the zip from the Release, or drop the folder in.
3. Tick the sources you want on the plugin card; the data downloads automatically. Press Check to see progress.

Requires Python 3.9 or later (standard library only).

## Self-check

```bash
python server/check.py
```

## License

MIT
