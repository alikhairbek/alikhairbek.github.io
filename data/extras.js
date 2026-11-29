/* Hand-kept list: the videos and code repositories that belong to published papers.
   Each entry is tied to its paper by DOI, so the page can link the two both ways.

   To add a video: put NAME.mp4 in assets/video/ and NAME.jpg (a 4:5 still) in assets/posters/,
   then add one line below. To add code: add one line with the repository name. */
window.SITE_DATA = window.SITE_DATA || {};

window.SITE_DATA.videos = [
  { doi: "10.1002/jcc.70524", file: "jcc-tmqm-homo-lumo", seconds: 62, width: 864, height: 864,
    en: "Our most accurate model was not the most reliable", ar: "أدقّ نماذجنا لم يكن أكثرها موثوقية" },
  { doi: "10.1021/acsearthspacechem.6c00266", file: "acs-esc-meteorite-conformal", seconds: 52, width: 864, height: 1080,
    en: "What is this asteroid made of?", ar: "ممَّ يتكوّن هذا الكويكب؟" },
  { doi: "10.1039/d6cp03239g", file: "pccp-ch-site-selectivity", seconds: 35, width: 864, height: 1080,
    en: "Which C–H bond reacts?", ar: "أيّ رابطة C⁠–⁠H تتفاعل؟" },
  { doi: "10.1002/jcc.70469", file: "jcc-actinide-electron-affinity", seconds: 39, width: 864, height: 1080,
    en: "Electron affinity climbs across the 5f series", ar: "الألفة الإلكترونية تتصاعد عبر سلسلة 5f" },
  { doi: "10.1016/j.calphad.2026.102978", file: "calphad-metalloid-nanoclusters", seconds: 46, width: 864, height: 1080,
    en: "Machine learning meets metalloid nanoclusters", ar: "تعلّم الآلة يلتقي العناقيد النانوية لأشباه الفلزات" },
  { doi: "10.1039/d6dt01228k", file: "dalton-ligand-carbonyl", seconds: 46, width: 864, height: 1080,
    en: "One ligand swap: how far does it retune the metal centre?", ar: "تبديل ربيطة واحدة: إلى أي حدّ يعيد ضبط المركز الفلزي؟" },
  { doi: "10.1039/d6cp01474g", file: "pccp-coinage-nanoclusters", seconds: 51, width: 864, height: 1080,
    en: "Which nanoclusters are “magic”?", ar: "أيّ العناقيد النانوية «سحرية»؟" },
  { doi: "10.1039/d6dt00462h", file: "dalton-actinide-formates", seconds: 60, width: 864, height: 1080,
    en: "What happens when uranium meets formic acid?", ar: "ماذا يحدث حين يلتقي اليورانيوم بحمض الفورميك؟" },
  { doi: "10.1002/jcc.70361", file: "jcc-pd-ni-narasaka-heck", seconds: 62, width: 864, height: 1080,
    en: "Can nickel replace palladium?", ar: "هل يحلّ النيكل محلّ البلاديوم؟" }
];

window.SITE_DATA.code = [
  { doi: "10.1002/jcc.70524", repo: "tmqm-gap-ml",
    en: "HOMO–LUMO gaps of 108,541 transition-metal complexes, with conformal uncertainty",
    ar: "فجوات HOMO⁠–⁠LUMO لـ 108,541 معقدًا من الفلزات الانتقالية مع تقدير مطابق للارتياب" },
  { doi: "10.1021/acsearthspacechem.6c00266", repo: "CP-SpectraSet",
    en: "Conformal classification of meteorite and asteroid spectra, with a desktop app in English and Arabic",
    ar: "تصنيف مطابق لأطياف النيازك والكويكبات، مع برنامج مكتبي بالعربية والإنجليزية" },
  { doi: "10.1039/d6cp03239g", repo: "conformal-regioselectivity",
    en: "Guaranteed-coverage prediction sets for aromatic C–H site selectivity",
    ar: "مجموعات تنبؤ بتغطية مضمونة لانتقائية الموضع في روابط C⁠–⁠H العطرية" },
  { doi: "10.1002/jcc.70469", repo: "actinide-iv-carboxylate-ea",
    en: "Explainable machine learning of actinide(IV) carboxylate electron affinities",
    ar: "تعلّم آلة قابل للتفسير للألفة الإلكترونية في كربوكسيلات الأكتينيدات (IV)" },
  { doi: "10.1039/d6cp01474g", repo: "CoinageClusterML",
    en: "Energies per atom and magic numbers of Cu, Ag and Au nanoclusters",
    ar: "الطاقة لكل ذرة والأعداد السحرية في عناقيد النحاس والفضة والذهب النانوية" }
];

window.SITE_DATA.github = "alikhairbek";
