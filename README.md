# alikhairbek.github.io

Research page of Ali A. Khairbek, in English and Arabic.

**بالعربية، باختصار:** قائمة المنشورات تتحدّث وحدها كل يوم اثنين من ORCID، ومعها ما يرسله ملفك في Web of Science إلى ORCID، ولا تحتاج منك أي إجراء. لقراءة Web of Science مباشرةً أيضًا أضف مفتاحًا مجانيًا مرة واحدة (الخطوات في قسم *Web of Science* أدناه). الفيديوهات وروابط الأكواد ونص السيرة وتواريخ العضويات تُعدَّل يدويًا كما في الأسفل. إذا توقف التحديث الأسبوعي (يوقفه GitHub بعد 60 يومًا بلا أي نشاط في المستودع)، افتح تبويب **Actions** واضغط **Enable workflow**.

## What updates by itself

| What | How | When |
|---|---|---|
| Publication list | `scripts/update_publications.py` reads the public ORCID record `0000-0002-0477-5896`, takes authors, volume and pages from Crossref, and rewrites `data/publications.js` | Every Monday (04:23 UTC), on every push, and on demand from the Actions tab |
| Web of Science, through ORCID | The Web of Science researcher profile `ABI-6624-2020` pushes its publications to ORCID. They arrive with their Web of Science accession number, which the page turns into a "Web of Science" link under the paper | With the list, no key needed |
| Web of Science, directly | With a key in the repository (see below) the same script also asks Web of Science for every document it attributes to the researcher, links each one, and adds any that ORCID does not have | With the list, once the key is added |
| Works added to ORCID between two runs | The page itself asks ORCID and adds anything new, in the visitor's browser | On each visit, at most twice a day per visitor |

If ORCID or Crossref cannot be reached, the list already in the repository stays as it is. If Web of Science cannot be reached or refuses the key, the list is still refreshed from ORCID and what was known from Web of Science is kept.

For a new paper to appear, it has to be in the ORCID record. Two settings make that automatic: Crossref auto-update inside ORCID, and ORCID syncing inside the Web of Science profile.

## Web of Science

Web of Science has no open door like ORCID's. Its official route is the **Web of Science Starter API**, which needs a personal key from Clarivate. The key is free; only the account holder can request it.

1. Sign in at <https://developer.clarivate.com> (create an account there if you have none), open **Web of Science Starter API** and subscribe to a plan:
   - *Free Trial*: open to anyone, 50 requests a day. Gives the list of indexed documents and their record links. No citation counts.
   - *Free Institutional Member*: for members of an organization that subscribes to Web of Science, 5,000 requests a day. Also gives the times-cited count of each paper.
2. When Clarivate approves the request, copy the API key from your applications there.
3. In this repository open **Settings → Secrets and variables → Actions → New repository secret**. Name it `WOS_API_KEY`, paste the key as the value, and save.
4. Open the **Actions** tab, choose *Update publications and publish the site*, and press **Run workflow** (or wait for Monday).

The weekly job uses one or two requests. With a plan that returns citation counts, each paper shows how often it has been cited in Web of Science, and the line under the list gives the total and the h-index computed from those counts. The key never appears on the page or in the repository files.

What no free route provides: the headline numbers of the profile page itself (verified peer reviews, the profile's own h-index and citation totals). Clarivate offers those only through its paid Researcher API.

## What is edited by hand

| To change | Edit |
|---|---|
| Any sentence on the page | `index.html`. Each sentence appears twice, once in an element with `class="en"` and once with `class="ar"` |
| A membership or its end date | `index.html`: search for `Membership valid until` (the Arabic twin is on the same line) |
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

## The cover

The cover is the black hole on the white page. `assets/img/cover-source.jpg` is the picture as it
was supplied (a night sky); the page shows `assets/img/cover-white.jpg`, made from it:

- the disk and its two lensed arcs keep their own pixels, with their light turned into ink of the
  same hue on white (bright parts keep their colour, faint parts become pale tints);
- the shadow inside the ring is kept and taken nearer to black; the ring and the strip of disk
  crossing it are kept as they are;
- the sky, its stars and every speck in it are removed, and the disk gets a soft glow made from its
  own light.

`assets/video/cover-white-loop.mp4` is a 12-second seamless loop laid over the middle of the
picture: the texture of the disk and arcs streams along its own strokes (the far side to the left,
the near side to the right, as a disk turning around the black hole looks from the side). Each
frame is put on white with the same masks as the still, so the two match. The whole picture also
slowly rolls, approaches and floats (`roll`, `breathe` and `sway` in `index.html`). Visitors who ask
their system for reduced motion see the still only.

Both files are made by the scripts in `scripts/cover` (Python with NumPy and OpenCV, and ffmpeg):

```
python3 scripts/cover/make_white.py assets/img/cover-source.jpg work
cp work/cover-white.jpg assets/img/ && cp work/cover-white-loop.mp4 assets/video/
```

`make_white.py` measures the picture (`geom.py`), renders the moving disk (`animate.py`) and puts
every frame on white (`whiten.py`). The position of the loop over the picture and the centre of
the black hole are written as percentages in the `.stage` rules of `index.html`. They belong to
this picture; another picture needs its own.

## One-time setting on GitHub

**Settings → Pages → Build and deployment → Source: GitHub Actions.** The workflow in `.github/workflows/site.yml` does the rest.

## If the weekly update stops

GitHub pauses scheduled workflows in a public repository after 60 days without any activity in it. Open the **Actions** tab, choose *Update publications and publish the site*, and press **Enable workflow**. Until then the page keeps finding new ORCID works on its own.

## Files

```
index.html                    the page: markup, styles and script
data/publications.js          generated; do not edit by hand
data/extras.js                videos and code links
data/overrides.json           corrections applied on top of ORCID, Crossref and Web of Science
scripts/update_publications.py, scripts/config.json
scripts/cover/                how the white cover and its loop are made from the source picture
assets/img, assets/posters, assets/video, assets/fonts
.github/workflows/site.yml    weekly update and publishing
```

Fonts are under the SIL Open Font License (see `assets/fonts/LICENSE.txt`).
