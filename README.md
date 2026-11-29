# alikhairbek.github.io

Research page of Ali A. Khairbek, in English and Arabic.

**بالعربية، باختصار:** قائمة المنشورات تتحدّث وحدها من ORCID كل يوم اثنين، ولا تحتاج منك أي إجراء. أما الفيديوهات وروابط الأكواد ونص السيرة فتُعدَّل يدويًا كما في الأسفل. إذا توقف التحديث الأسبوعي (يوقفه GitHub بعد 60 يومًا بلا أي نشاط في المستودع)، افتح تبويب **Actions** واضغط **Enable workflow**.

## What updates by itself

| What | How | When |
|---|---|---|
| Publication list | `scripts/update_publications.py` reads the public ORCID record `0000-0002-0477-5896`, takes authors, volume and pages from Crossref, and rewrites `data/publications.js` | Every Monday (04:23 UTC), on every push, and on demand from the Actions tab |
| Works added to ORCID between two runs | The page itself asks ORCID and adds anything new, in the visitor's browser | On each visit, at most twice a day per visitor |

No password, token or API key is involved. If ORCID or Crossref cannot be reached, the list already in the repository stays as it is.

For a new paper to appear, it has to be in the ORCID record. Turning on Crossref auto-update inside ORCID makes that automatic as well.

## What is edited by hand

| To change | Edit |
|---|---|
| Any sentence on the page | `index.html`. Each sentence appears twice, once in an element with `class="en"` and once with `class="ar"` |
| A video or a code link | `data/extras.js` (one line per item, tied to its paper by DOI) |
| A wrong title, journal name or author list coming from a publisher | `data/overrides.json` |
| How a co-author's name is spelled across all papers | `scripts/config.json`, under `author_aliases` |

### Adding a video

1. Compress it for the web and name it after the paper:

   ```
   ffmpeg -i input.mp4 -vf "scale=864:-2" -r 30 -c:v libx264 -preset slow -crf 25 -pix_fmt yuv420p -c:a aac -b:a 112k -movflags +faststart assets/video/NAME.mp4
   ```

2. Save a 4:5 still for the card:

   ```
   ffmpeg -ss 3.5 -i assets/video/NAME.mp4 -frames:v 1 -vf "scale=640:800" assets/posters/NAME.jpg
   ```

3. Add one line to `data/extras.js` with the paper's DOI, `file: "NAME"`, the length in seconds, and a short title in both languages.

The video then shows up in the video row and as a "Watch the video" link under its paper.

## One-time setting on GitHub

**Settings → Pages → Build and deployment → Source: GitHub Actions.** The workflow in `.github/workflows/site.yml` does the rest.

## If the weekly update stops

GitHub pauses scheduled workflows in a public repository after 60 days without any activity in it. Open the **Actions** tab, choose *Update publications and publish the site*, and press **Enable workflow**. Until then the page keeps finding new ORCID works on its own.

## Files

```
index.html                    the page: markup, styles and script
data/publications.js          generated; do not edit by hand
data/extras.js                videos and code links
data/overrides.json           corrections applied on top of ORCID and Crossref
scripts/update_publications.py, scripts/config.json
assets/img, assets/posters, assets/video, assets/fonts
.github/workflows/site.yml    weekly update and publishing
```

The hero image and loop were computed for this page: light paths around a non-rotating (Schwarzschild) black hole with a thin accretion disk, coloured by temperature and Doppler shift. Fonts are under the SIL Open Font License (see `assets/fonts/LICENSE.txt`).
