/**
 * Registry of 9 animation styles for engine-vid (100% free + Gemini Pro hybrid flow).
 * Maps each style_preset to its execution track, defaults, and local 3D-Styles-Pack references.
 */
const fs = require('fs');
const path = require('path');

const PACK_ROOT = process.env.STYLES_PACK_DIR || 'D:\\AG\\03_Resources\\3D-Styles-Pack';

const STYLE_PRESETS = {
  'editorial-motion': {
    id: 'editorial-motion',
    name: 'Editorial Motion 2D',
    track: 'cloud_fast',
    recommended_scene_type: 'canvas',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 30,
    default_lufs: -14,
    default_caption_style: 'none',
    default_font: 'StudioSans',
    default_bgm_mood: 'explainer',
    default_transition: 'fade',
    default_postprocess: 'clean',
    palette: ['#0B0F19', '#F8FAFC', '#38BDF8', '#FACC15'],
    description: 'Motion graphics 2D modern, bersih, cepat, 0% beban laptop di GitHub Actions.',
    guide_path: null,
    refs_dir: null
  },
  'evidence-board': {
    id: 'evidence-board',
    name: 'Documentary Evidence Board',
    track: 'cloud_fast',
    recommended_scene_type: 'canvas',
    recommended_backend: 'github',
    default_aspect_ratio: '16:9',
    default_fps: 30,
    default_lufs: -14,
    default_caption_style: 'none',
    default_font: 'JetBrainsMono',
    default_bgm_mood: 'misteri',
    default_transition: 'fade',
    default_postprocess: 'editorial_grain',
    palette: ['#0B1A22', '#E8DFCA', '#D93829', '#C8A45D'],
    description: 'Dokumenter investigasi ala Netflix: papan teal gelap, peta, pin & benang merah, memo ketik, stempel.',
    guide_path: path.join(PACK_ROOT, 'documentary-evidence-board', 'GEMINI_NEON_SKILL.md'),
    refs_dir: path.join(PACK_ROOT, 'documentary-evidence-board', 'refs')
  },
  'mascot-explainer': {
    id: 'mascot-explainer',
    name: 'Mascot Explainer Reels',
    track: 'cloud_fast',
    recommended_scene_type: 'canvas',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 30,
    default_lufs: -17,
    default_caption_style: 'none',
    default_font: 'Poppins',
    default_bgm_mood: 'ceria',
    default_transition: 'none',
    default_postprocess: 'clean',
    palette: ['#000000', '#FFFFFF', '#3B82F6', '#9CA3AF'],
    description: 'Tech explainer 3 zona: caption kotak seleksi biru di atas, analogi visual di tengah, maskot reaktif s.voiceLevel di bawah.',
    guide_path: path.join(PACK_ROOT, 'mascot-explainer-reels', 'MASCOT_EXPLAINER_PROMPT.md'),
    refs_dir: path.join(PACK_ROOT, 'mascot-explainer-reels', 'refs')
  },
  'pixel-machine': {
    id: 'pixel-machine',
    name: 'Slow-Mo Pixel Machine',
    track: 'cloud_fast',
    recommended_scene_type: 'blender_py',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 60,
    default_lufs: -14,
    default_caption_style: 'none',
    default_font: 'JetBrainsMono',
    default_bgm_mood: 'tech',
    default_transition: 'none',
    default_postprocess: 'clean',
    palette: ['#18181B', '#F4F4F5', '#22D3EE', '#F97316'],
    description: 'Mesin 3D cel-shaded gaya pixel 270x480 + Bayer 4x4 dithering dengan speed ladder slow-mo (2x..1024x) dan HUD RPM.',
    guide_path: path.join(PACK_ROOT, 'pixel-explainer-reels', 'PIXEL_EXPLAINER_PROMPT.md'),
    refs_dir: path.join(PACK_ROOT, 'pixel-explainer-reels', 'refs')
  },
  'blocky-story': {
    id: 'blocky-story',
    name: 'Blocky Toy Story Reels',
    track: 'cloud_fast',
    recommended_scene_type: 'blender_py',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 30,
    default_lufs: -17,
    default_caption_style: 'blocky_karaoke',
    default_font: 'Fredoka',
    default_bgm_mood: 'lucu',
    default_transition: 'none',
    default_postprocess: 'clean',
    palette: ['#38BDF8', '#FEF08A', '#EF4444', '#22C55E'],
    description: 'Cerita komedi cepat karakter blok/toy 3D berbevel 8% dengan kain rajut mikro, decal wajah instan, dan twist ending.',
    guide_path: path.join(PACK_ROOT, 'roblox-style-story-reels', 'BLOCKY_STORY_REELS_PROMPT.md'),
    refs_dir: path.join(PACK_ROOT, 'roblox-style-story-reels', 'refs')
  },
  'stickman-3d': {
    id: 'stickman-3d',
    name: 'Stickman 3D Diorama',
    track: 'deep_3d_local',
    recommended_scene_type: 'blender_py',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 30,
    default_lufs: -14,
    default_caption_style: 'stickman_pop',
    default_font: 'Poppins',
    default_bgm_mood: 'semangat',
    default_transition: 'fade',
    default_postprocess: 'clean',
    palette: ['#FFFDF7', '#1E1B4B', '#F59E0B', '#0EA5E9'],
    description: 'Stickman 2D rubber-hose bertinta datar di dunia 3D diorama terlukis (Blender 5.3 + blender_lib + 12-shard Cloud Farm).',
    guide_path: path.join(PACK_ROOT, 'stickman-3d-style', 'ANTIGRAVITY_PROMPT.md'),
    refs_dir: path.join(PACK_ROOT, 'stickman-3d-style', 'refs')
  },
  'mannequin-doc': {
    id: 'mannequin-doc',
    name: 'Mannequin True-Crime 3D',
    track: 'deep_3d_local',
    recommended_scene_type: 'blender_py',
    recommended_backend: 'github',
    default_aspect_ratio: '2.35:1',
    default_fps: 25,
    default_lufs: -18,
    default_caption_style: 'none',
    default_font: 'Poppins',
    default_bgm_mood: 'tegang',
    default_transition: 'fade',
    default_postprocess: 'editorial_grain',
    palette: ['#09090B', '#E4E4E7', '#DC2626', '#71717A'],
    description: 'Dokumenter true-crime gelap low-key ala Fern: manekin putih PBR clearcoat, grid merah-hitam, dan dokumen bukti.',
    guide_path: path.join(PACK_ROOT, 'mannequin-doc-3d', 'MANNEQUIN_DOC_PROMPT.md'),
    refs_dir: path.join(PACK_ROOT, 'mannequin-doc-3d', 'refs')
  },
  'photoreal-explainer': {
    id: 'photoreal-explainer',
    name: 'Photoreal 3D Explainer',
    track: 'deep_3d_local',
    recommended_scene_type: 'blender_py',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 30,
    default_lufs: -14,
    default_caption_style: 'photoreal_plain',
    default_font: 'Poppins',
    default_bgm_mood: 'cinematic',
    default_transition: 'fade',
    default_postprocess: 'clean',
    palette: ['#0F172A', '#FFFFFF', '#06B6D4', '#F59E0B'],
    description: 'Explainer 3D mengilap bergaya komersial / scale journey (jalur Blender 5.3 Cycles + 12-shard Cloud Farm).',
    guide_path: path.join(PACK_ROOT, 'photoreal-3d-explainer-shorts', 'PHOTOREAL_3D_SHORTS_PROMPT.md'),
    refs_dir: path.join(PACK_ROOT, 'photoreal-3d-explainer-shorts', 'refs')
  },
  'ink-story-flow': {
    id: 'ink-story-flow',
    name: 'Ink Story Ligne-Claire (Gemini Pro Hybrid)',
    track: 'hybrid_gemini_pro',
    recommended_scene_type: 'ai_video',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 24,
    default_lufs: -16,
    default_caption_style: 'ink_story',
    default_font: 'Poppins',
    default_bgm_mood: 'hangat',
    default_transition: 'fade',
    default_postprocess: 'clean',
    palette: ['#FAF5E8', '#1F2937', '#D97706', '#2563EB'],
    description: 'Cerita vertikal ligne-claire: Dual Character+Location Sheet + Start/End Frame orbit di Google Flow (Veo 3.1) dirakit 24 FPS.',
    guide_path: path.join(PACK_ROOT, 'ink-story-shorts', 'ANTIGRAVITY_GUIDE_INK_STORY_SHORTS.md'),
    refs_dir: path.join(PACK_ROOT, 'ink-story-shorts', 'refs')
  },
  'painterly-action-2d': {
    id: 'painterly-action-2d',
    name: 'Painterly Cel Action-Comedy 2D (Gemini Pro Hybrid)',
    track: 'hybrid_gemini_pro',
    recommended_scene_type: 'ai_video',
    recommended_backend: 'github',
    default_aspect_ratio: '9:16',
    default_fps: 24,
    default_lufs: -16,
    default_caption_style: 'none',
    default_font: 'Poppins',
    default_bgm_mood: 'cinematic',
    default_transition: 'none',
    default_postprocess: 'clean',
    palette: ['#1C1917', '#F59E0B', '#22C55E', '#FEF3C7'],
    description: 'Animasi 2D painterly cel aksi-komedi (16:9 letterbox dalam bingkai 9:16, tanpa subtitle, fokus foley & staging ala @houseof_kang).',
    guide_path: null,
    refs_dir: null
  }
};

const STYLE_IDS = Object.keys(STYLE_PRESETS);

function getStylePreset(id) {
  return STYLE_PRESETS[id] || null;
}

function listStyleSummaries() {
  return STYLE_IDS.map(id => {
    const p = STYLE_PRESETS[id];
    const guideExists = Boolean(p.guide_path && fs.existsSync(p.guide_path));
    let refsCount = 0;
    if (p.refs_dir && fs.existsSync(p.refs_dir)) {
      refsCount = fs.readdirSync(p.refs_dir).filter(f => /\.(jpg|jpeg|png)$/i.test(f)).length;
    }
    return {
      ...p,
      guide_exists: guideExists,
      refs_count: refsCount
    };
  });
}

module.exports = {
  STYLE_PRESETS,
  STYLE_IDS,
  getStylePreset,
  listStyleSummaries
};
