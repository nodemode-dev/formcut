# Manual: FormCut on Android

FormCut for Android is the same editor and engine as on a computer, for Android 14 or later on 64-bit Arm (arm64): tablets and desktop mode first, phones with a narrow layout. It is new in v2.37.0 and has not yet been run on a real device, so expect rough edges and report what you find.

## Installing

Download `formcut-<version>-android-arm64.apk` from the FormCut release, open it on the device, and allow installs from that source when Android asks.

## The screen

The window is the desktop's window with its whole menu row (File, Edit, View, Extensions, Window, Help). On a phone the narrow layout puts the panes one after another.

## What works

The timeline and its preview, effects and compositing (on the device's graphics processor through WebGPU where it has it, otherwise on the processor), the colour grade and masks, captions, cutout and point to select, import and export, the language model providers and the Assistant.

## What does not

Tracking, stabilising and the other routines FormCut has not ported say "Not available on Android". A custom WGSL shader, the audio and video plugins (CLAP, VST3, LV2, OFX), local image generation and local speech are desktop features. File > Collect files… is not available: Android gives FormCut no folder to collect into, so save the project file instead.

## Opening files

Share a video, sound, picture or project to FormCut from another app, or open it with FormCut, or use Add media. Files come in up to 4 GB each.

## Saving and exporting

Every export and every project file is saved through Android's save sheet (ACTION_CREATE_DOCUMENT):

1. Export as usual (File > Export, Start export), or File > Save as project file….
2. Android's save sheet opens. Choose the folder and the name, and save.

## Agents through Termux

Claude Code, Codex, OpenCode and Grok Build can run on the device inside Termux, and the Agent terminal lists the ones Termux has. Two steps once:

1. Allow FormCut to run commands in Termux: Android Settings, Apps, FormCut, Permissions.
2. Add `allow-external-apps=true` to Termux's termux.properties file.

Ollama is reached by its address. Any language model provider works from the app itself. This path has not been tested on a device.

## Related

[[User-Manual]] · [[Android]] · [[Manual-Export-and-Saving]]
