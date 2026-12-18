# Manual: Colour, effects and audio

Everything you can do to how a clip looks and sounds. Every effect is drawn by the same renderer as the export, so the thumbnail and the preview show what you will get.

## Colour

Select a clip and open the inspector's **Color** group.

- **The colour panel**: Basic controls, Primaries, Wheels (lift, gamma and gain; drag to balance, double-click to reset), Curves (click to add a point, drag to move, double-click to remove), and LUT looks. Copy grade, Paste grade and Reset grade work on the selected clip.
- **Scopes**: waveform, parade, vectorscope and histogram, beside the preview.
- **LUTs**: upload a .cube LUT (3D or 1D) and use it as a look at any intensity. A 3D LUT is sampled trilinear or tetrahedral, as you choose.
- **Log footage**: set the clip's input colour to the camera Log it was shot in (Canon Log 3 or Canon Log 2 with Cinema Gamut, S-Log3 with S-Gamut3.Cine, V-Log with V-Gamut, LogC3 with ALEXA Wide Gamut); it is taken to Rec.709 before the grade. When the file names its Log in its metadata, the section offers it, but nothing is applied until you choose it.
- **Filters** tab: ready-made colour grades, applied with one click and an amount.

## Effects and transitions

- The **Effects**, **Filters** and **Transitions** tabs list what the engine offers (the README counts 76 video effects in Blur, Stylize, Distort, Texture, Looks, Masks and Cutout; 74 colour grades; 23 transitions; 48 audio chains). Each card's thumbnail is a real render. Click a card to add it to the selected clip, or take it off.
- Effects stack top to bottom. Each has an amount, and its own settings as sliders with a reset to the default.
- An **adjustment layer** applies a stack to every track beneath it.
- **Community packages**: import an effect package from the effects browser, or share a caption look (Share this look in the Captions panel).
- **Custom shader** (Advanced, Effects group): upload a .wgsl shader. Not available on Android.
- **Plugins** (desktop): CLAP, VST3, LV2 and AudioUnit audio effects, and OFX video effects, installed in their usual folders, appear in the plugin list; a plugin's own window opens from its effect.

## Masks, keying and cutout

- **Mask** (inspector, Adjust): fourteen shapes with angle, feather and invert, or draw a path with the pen tool and edit its anchors and handles. Linear and inverted masks too.
- **Key**: a chroma key. Pick the screen colour (green by default), turn it on, and set Similarity, Blend, Spill and the key mode.
- **Remove background** works out of the box with the bundled object cutout model. Studio, Local models adds others: A person, Fine edges, Video matting (people) and Point to select, where you click what to keep.

## Tracking

- **Track motion to keyframes**: select the clip to animate, press the button, then click the subject on the stage. FormCut follows it and writes keyframes.
- Planar tracking, screen replacement and stabilising are described on [[Architecture]]; they are not available on Android.

## Audio

- **Volume** (0 to 4 times) and **Pan**, keyframable, in the inspector's Audio group.
- **Audio chains** in four groups, Voice, Tone, Space and Clean, each with an amount. In Easy: Voice effects and Denoise in the tray.
- **Fade** in and out, ducking music under speech, and tape-style pitch with speed.
- **Mixer** (Advanced): a strip per track with its inserts (audio effects and plugins), and meters with the master's loudness.
- **Export** can aim at a loudness target with a true-peak ceiling ([[Manual-Export-and-Saving]]).

## Related

[[User-Manual]] · [[Manual-Editing]] · [[Creator-workflow]] · [[Models]]
