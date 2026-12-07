# Imago studio

Import real MIDI, read a photo's culture, rewrite the MIDI five ways, resample the sounds you choose with Stable Audio 3, and switch each track between its original instrument and the new samples.

```
your MIDI (Ableton export) ─► tracks ─┬─► Rewrite ×5 (LLM, culture brief + your rules) ─► checker ─► versions O,1-5 per track
photo ─► cover neighbours ─► LLM culture reading ─► WASABI artists ─┘
                                   └─► per-role sound sources ─► Resample (Stable Audio 3) ─► slicer ─► pick by ear ─► Samples per track
                                                                              Export for Live: MIDI per track per version (with CC), picked samples
```

## The show (slides plus the live demo)

`http://localhost:5180/show` is the pitch, with the app running inside it. Press F for full screen.

1. *Synth*aesthesia: what does an image say about sound?
2. Method: a diagram of photo, album artwork and WASABI, the reading, new MIDI and new sounds. The **method switch** is here: choose it before the photo arrives.
3. "We need someone with exceptional visual taste", with the QR code (or an upload). The photo lands on the slide.
4. The stage: the loop, the photo panel, the new loops.
5. Stable Audio: the photo beside the sound prompt written for every part.
6. The stage again, with the photo's samples switched on.
7. Where this can go: audience / live, and VST.
8. Future development: granular controls and the image dataset, with small moving examples.

**Three methods**
- **WASABI** (the original): record sleeves that look like the photo and a WASABI artist search ground the reading.
- **Prompt**: the model reads the photo from its own knowledge of music. No sleeves, no WASABI. The panel shows no evidence sections.
- **Genre**: grounded like WASABI, then the rewrite is pushed hard: the loop is rebuilt in the chosen style (drums, bass, feel), keeping the melodic motifs and the tempo.

The method is fixed when a photo is read, so switch it before the scan.

**On the stage**
- The photo is read in the background as soon as it arrives. When the reading lands, the panel opens on the left.
- "It points to" is a row of choices. Click one or more, then **Transform the loop**: three new loops are written for the loop on stage at that moment, and every sound in it is resampled, both in the background. Choosing nothing follows the whole reading. The chosen direction also steers the sample prompts.
- New loops appear as bubbles under the notes. The Instruments / Photo samples switch stays out of the way until slide 6, which turns the samples on by itself.
- Click the notes to open the tracks. Each track has S (solo), M (mute) and G/O: G plays the generated notes, O keeps the original for that track, so you can keep only the new bassline. They all return to G on the next transform.
- Click a track to edit it (drum grid or piano roll) and to pick its sounds.

**Keys.** Arrows or a clicker change slide. On the stage: Space plays and stops, 0 to 3 choose the original or a new loop, S switches instruments and photo samples, T opens the tracks, I folds the photo panel, Ctrl+Z undoes a note edit.

**Getting the photo from a phone: the relay (recommended)**
The `relay` folder is a tiny web app for Heroku. The QR code points at it, phones send the photo there, and this computer collects it a second later. Phones never need to reach your laptop, so venue Wi-Fi does not matter. `relay/README.txt` has the seven commands. Then add `RELAY_URL` and `RELAY_KEY` to `.env` and restart. If the address or key is wrong, the slide says so under the code.

Without the relay the code points at this computer, which only works when the phones share its network (allow Python through the Windows firewall when asked).

**Before you present**
- Both keys in `.env`: `ANTHROPIC_API_KEY` (reading and rewriting) and `STABILITY_API_KEY` (samples). One transform costs about 96 Stable Audio credits on a five-track loop.
- Logos live in `public/logo/`: `musicbrainz-picard.webp` (album artwork), `c4dm.webp` (WASABI, shown dark on the light card), `stability.png` (new sounds and the Stable Audio slide). The reading shows the Anthropic logo once you save the official file as `public/logo/anthropic.svg` (or `.png`); until then it shows a plain dot. A `stable-audio.svg` there takes over from the Stability logo on the Stable Audio slide.
- The photo slide has "Upload a photo instead": a drop zone replaces the QR code (drag a file anywhere on the slide, or click to choose). The choice is remembered, and "Use the QR code" switches back.
- Several photos: the first goes on stage, the rest wait as thumbnails in the panel. "new" clears them. Photos read before sit there dimmed as a fallback.
- Rehearse once end to end with your own phone.

`tools/build_show.py` rebuilds the page from `tools/show_template.html` and refreshes the relay's copy of the phone page. The QR code is drawn by qrcode-generator (Kazuhiko Arase, MIT), in `public/vendor/`.

## More record sleeves

The index has 322 sleeves from 170 of the 700 artists in `covers/slice.csv`. The fetch carries on where it stopped:

    py covers/harvest.py fetch --slice covers/slice.csv --out covers --contact you@example.com --per-artist 3
    py culture.py index

The first line asks MusicBrainz and the Cover Art Archive politely (about one artist a second, so 15 to 30 minutes for the rest). The second embeds every sleeve with CLIP and replaces `covers/clip.npy`; restart the app afterwards. The sleeves only feed "record sleeves that look like it". The WASABI search is separate: it already searches about 2,270 electronic artists by their tags on every reading, whatever the number of sleeves.

## Genre loops (start here)

**Genre loops** in the header opens six clean 8-bar loops written for transforming. Each pick makes a fresh project, so the originals stay put.

| Loop | BPM | Key | Tracks |
|---|---|---|---|
| Deep house | 122 | A minor | drums, rolling bass, Rhodes stabs, pad, vocal hook from bar 5 |
| Piano house | 124 | G major | drums, 90s piano riff, octave bass, strings, choir |
| UK garage 2-step | 132 | F minor | shuffled 2-step drums, organ bass, swung stabs, vocal chops, pad |
| DnB halfstep | 172 | D minor | half-time drums, sub, reese with filter wobbles, dark pad, kalimba pings |
| Rolling techno | 130 | A minor | drums with a dotted-8th rim, rumble bass, dub stab, acid from bar 3, atmos |
| Amapiano | 112 | G minor | soft kick, shakers and wood perc, log drum, Rhodes, pad, flute |

Every track has one clear role, the swing is written in where the genre needs it, and filter and level moves are CC lanes. The MIDI files are in `starters/` if you want them in Live directly; `py starters/make_starters.py` regenerates them.

## Working in the background

Nothing makes you wait any more. Reading a photo, writing new loops and generating samples all run as background jobs, shown in a bar under the header with their steps. Keep playing, switch loops, edit notes.

- **Photos are separate from loops.** Drop a photo once (it starts reading straight away if you have a Claude API key). Every loop without its own photo follows the newest one, so you can audition the genre loops while it reads, then make new loops on whichever you like. Thumbnails above the photo switch a loop to another photo. A loop keeps its photo once you rewrite or resample it.
- **Make 1, 3 or 5 new loops.** Each is its own request, sent together, and appears as it lands. "Add to the ones I have" keeps earlier versions (up to 9); the x on a version removes it.
- **Everything is kept, per loop and per photo.** Each run of new loops is saved as a set, tagged with the photo it came from. "Everything made for this loop" lists them by photo: tick a set to put it on the version switch, Hear it, or delete it. "Go back to this photo" (or its thumbnail) brings back that photo's reading, its new loops and the samples you chose with it. Under the photo, "Made with this photo" lists every loop you used it on, with Open.
- **Named by their photo.** Name a photo (rename, under it) and everything made from it carries the name: samples are "Red room kick 2.3" until you rename them in the box under their row, and new loops show the photo on their card and on their version buttons (click a version's name to rename it). Sample squares show the photo they came from and are grouped by it, and "From your other loops" groups every sample you have made for that sound by photo: click to hear, then Use. The export names clips "1 Red room roller (Red room).mid", names sample files by their sample name, and includes the photos.
- **Copied prompts wait for you.** Copy prompt (no API key) parks the request in the bar at the top, tied to the loop and photo it was copied from. Switch loops, look around, then Paste reply in that bar: the result lands where it belongs.

## Sampling with Stable Audio

- **Sampler.** "Open in sampler" on any sample shows the whole take Stable Audio returned, with the slicer's cuts. Click a slice to hear it, drag its edges, drag across an empty stretch for a new slice, or "Slice again" with more or less sensitivity. Each slice has gain, fade in, fade out, tune and reverse. Saving re-cuts the file from the take, so nothing is lost.
- **In the background, or all at once.** Generate no longer blocks. "Sample every track" makes one take for every sound that has none (it shows the cost first and needs a second click), and switches the first good slice in.
- **Several samples per sound.** Shift-click squares to use more than one. Drum hits take turns, so repeated hats stop sounding identical. Pitched samples split the keyboard by root; tick "low, middle and high notes" to generate three roots.
- **More like this.** Sends a sample back through Stable Audio's audio-to-audio and returns new ones shaped like it (8 credits), with three amounts of drift.
- **Credits.** The drawer shows what a run costs and what is left on the key.

## Editing

- **Edit notes** on any track (or click its notes) opens a piano roll on the version you are playing. Click to add, drag to move, drag the right edge to lengthen, right-click or double-click to delete, Delete and arrow keys on the selected note, Ctrl+Z to undo. Drag in the velocity lane under it to set loudness. Snap goes from 1/4 to 1/32 or off. Edits play straight away and save themselves.
- **Edit / kit map** on a drum track shows one lane per drum, each with its own sound: mix kits freely (909 kick, jungle snare, 808 hats), set a lane to Off, or add a lane.
- **This loop** sets swing (50 to 75%), transpose (drums stay put), volume and a click. The BPM box in the header changes tempo, even while playing. Tempo, swing and transpose all go into the export.

## Base sounds (preview before resampling)

Each track has a **Base** sound picker with a ▶ to hear it. Defaults by role: drums get the Jungle break kit, bass Synth bass 2, keys Electric piano, pad Warm pad, pluck Pizzicato, lead Saw lead, vocal Choir. Sub stays a sine. Pick "Light synth" for the old built-in synth.

- Drum kits: 808, 909, Jungle break, Lo-fi. Synthesised by `tools/build_sounds.py`, yours to use.
- Instruments: 23 from the FluidR3_GM soundfont by Frank Wen, CC BY 3.0, via gleitz/midi-js-soundfonts. Sampled every third semitone and repitched in the browser.
- Rebuild or extend: `py tools/build_sounds.py` (needs internet for the instruments; `--no-inst` redoes only the kits).

The header meter shows output level. If the loop runs but the meter stays flat, the app says so (usually a muted tab or the wrong output device).

## Run it

**Windows:** double-click `setup.bat` (installs packages, offers the optional cover and WASABI search, asks for your keys), then `run.bat`. It opens http://localhost:5180.

**Git Bash, macOS, Linux:** `sh setup.sh`, then `sh run.sh`.

Notes from the first Windows install:
- `python` on Windows can be a Microsoft Store shortcut that only prints "Python was not found". The scripts use the `py` launcher instead, or find your real python.exe. By hand: `py server.py`, `py -m pip install ...`.
- Do not install from wsim-tools' own `requirements.txt`. Its pins (`numpy<2`, `transformers<4.47`) have no wheels for Python 3.13 or 3.14, so pip tries to compile `tokenizers` from Rust and fails at `link.exe`. wsim-tools runs fine on current versions (tested: numpy 2.5, transformers 5.26, sentence-transformers 6.3, Python 3.14). Use `requirements-culture.txt`.
- Install `torch` and `torchvision` in one command so their versions match.
- Keys go in `.env`. `setup_keys.py` writes it; the server also reads files written by PowerShell (UTF-16) or `echo` with quotes.
- The cover and WASABI searches are optional. Without them the app starts and says what is switched off.

The demo project opens first: a 4-bar liquid DnB loop with the croissant photo, its culture reading, five rewrites and a starter set of generated samples.
**The demo MIDI was written by Claude in the genre's style. It is not from a real record.** Use your own:

## Getting real MIDI in

**Import MIDI** takes one file or many at once. Then the import panel opens:

| You have | Do this |
|---|---|
| One file with every part (a whole song or set, like the Opal transcription) | Import it alone. Each MIDI track becomes a track. |
| Stems as separate files (`..._drums.mid`, `..._bass.mid`, `..._vocals.mid`, `..._other.mid`) | Select all of them in one go. They merge into one project, and the shared part of the names ("MIDI 08 - Burial - Unite") becomes the project name. |
| Clips exported from Ableton (one per track, same length) | Same as stems. |
| More parts later | Not yet: re-import the whole set. |

The panel then shows three things, all editable:
- **Tracks:** each gets a role (drums, sub, bass, keys, pad, pluck, lead, vocal, fx) from its name, its General MIDI instrument, then its notes, with the reason shown. It warns when they disagree (Opal's "electric_bass" plays up to note 96, so it is flagged). Untick tracks you do not want.
- **Where the beats are:** files transcribed from audio usually say 120 BPM because that is the MIDI default. The app tests whether the notes sit on the file's own beat grid ("keep the file's beats", as with the Burial stems) or on some other tempo ("re-time", as with Opal at 127). Scores are shown above chance, so fast and slow tempos compare fairly. Nudge beat 1 by a 16th if bar 1 starts in the wrong place.
- **Play at:** the tempo the loop plays at. When a file has no real tempo, the beats can be right while the tempo is unknown: set it by ear.
- **Section:** a map of notes per bar for each track. Click to choose the bars to loop (4, 8, 16 or 32). Suggest picks the stretch where most parts play, counting drums and bass most.

**Change section** reopens the panel later. Rebuilding keeps samples and picks, and clears rewrites (the notes changed).

**Samples follow roles.** In Resample, every sound shows the samples you made in other projects for the same sound (a kick for a kick, a bass note for a bass). Click one to use it here: it is copied in, and plays from its measured root note. ★ marks the ones you picked there.

## The flow, and where you are in control

1. **Photo, then Read culture.** You see the cover neighbours, the model's references, the sound description it sends to the WASABI search, the artists that search returns, the production line, and one sound source per role. Everything is editable before anything costs money.
2. **Rewrite five ways.** Versions go from respectful (V1) to bold (V5). Your rules for the rewrite are in a box under the button. "Keep to the source's notes" snaps anything outside the song's notes back in, and every repair is listed on the version card.
3. **Per track: Plays O / 1-5.** Mix versions per track, or "All tracks" to hear one version everywhere.
4. **Resample a track.** One prompt per sound (each drum voice, or one note for a pitched track). Edit it, choose takes (8 credits each), Generate. Tap squares to hear and pick. The track's Sound switches to Samples; switch back to Original any time.
5. **Export for Live.** `tracks/<track>/*.mid` (drag a folder's files onto a MIDI track and they land one clip per scene row, CC as clip envelopes), `full scenes/`, and `samples/` named by pad (C1 = MIDI 36) or by root note for Simpler.

"Original" in this app is a stand-in synth. In Live it is your own instrument on that track.

## Culture: where it comes from

| Evidence | What it is | How good it is (tested here) |
|---|---|---|
| Cover neighbours | CLIP embedding of the photo against WASABI-linked album covers (`covers/`) | Only 322 covers so far (the harvest was stopped). It matches layout and colour more than culture: minimal covers on white came up for every test image. Needs thousands of covers. |
| Model reading | A vision model reads the photo, using the covers as evidence, and writes references, production and role sources | This is the "culture" lens you liked. It is the model's knowledge, not data. |
| WASABI artists | The model's sound description run through wsim-tools text-to-artist, restricted to electronic artists | Grounds the words in the dataset. Good where WASABI covers the scene (French house returned Bob Sinclar, Martin Solveig, Modjo); thin for drum and bass. |

More covers: `python covers/harvest.py fetch --slice covers/slice.csv --out covers --contact you@example.com --per-artist 2`, then `python culture.py index`. About 9 s per artist. Cover images are shown from the Cover Art Archive, not copied into the app.

## Files

```
server.py        the app server (Python, no framework)
midifile.py      MIDI in and out, multi-track, with CC
culture.py       covers, WASABI search, the culture reading
rewrite.py       MIDI as compact text for the model, and the checker for its reply
resample.py      culture prompts per voice, Stable Audio calls, slicing
sa3.py slicer.py Stable Audio 3 client and one-shot slicer
prompts/         culture.txt, rewrite.txt (edit freely)
public/          the page
demo/            the demo MIDI, the scripts that wrote its reading and versions, and its saved state
data/            your projects (created on first run)
```

Not tested: the live model calls (no Anthropic key in the build session; the demo reading and versions were written by Claude in the same format and went through the same checker), and loading the exports into Live.
