import { customPresetToView } from '../../utils/customCaptionPresetParser';
import { MOTION_PACK_50 } from './motionPack50';

const CUSTOM_CAPTION_JSON_MODULES = import.meta.glob('../../constants/captionPresets/*.json', {
  eager: true,
});

const CUSTOM_CAPTION_PRESETS = Object.values(CUSTOM_CAPTION_JSON_MODULES)
  .map((mod) => customPresetToView(mod?.default || mod))
  .sort((a, b) => a.name.localeCompare(b.name));

/**
 * 50 Original CaparyAI Caption Templates across 10 Categories (5 per category)
 * plus 5 exact user-provided JSON caption presets (55 total).
 * Independently designed for Hindi, Hinglish, English, and multilingual video workflows.
 */

function defineTemplate({
  id,
  name,
  category,
  description,
  sample = ['Style', 'you want.'],
  maxChars = 30,
  maxLines = 2,
  effect = 'none',
  activeScale = 1,
  style = {},
}) {
  return {
    id,
    name,
    category,
    description,
    sample,
    maxChars,
    maxLines,
    style: {
      templateId: id,
      fontFamily: 'Inter',
      fontSize: 68,
      fontWeight: 700,
      bold: true,
      italic: false,
      uppercase: false,
      textColor: '#FFFFFF',
      highlightColor: '#22D3EE',
      upcomingColor: null,
      outlineColor: '#000000',
      outlineWidth: 2.5,
      bgColor: 'transparent',
      borderRadius: 10,
      padding: '6px 14px',
      letterSpacing: 0,
      lineHeight: 1.18,
      shadow: '0 2px 10px rgba(0,0,0,0.8)',
      position: 'bottom',
      alignment: 'center',
      posX: 50,
      posY: 82,
      rotation: 0,
      animation: 'fade',
      wordHighlight: true,
      effect,
      activeScale,
      maxWidthPct: 88,
      ...style,
    },
  };
}

export const TEMPLATE_CATEGORIES = [
  { id: 'viral', label: 'Viral & Reels', cardType: 'compact' },
  { id: 'cinematic', label: 'Cinematic', cardType: 'portrait' },
  { id: 'modern', label: 'Modern Minimal', cardType: 'portrait' },
  { id: 'podcast', label: 'Podcast & Interview', cardType: 'portrait' },
  { id: 'gaming', label: 'Gaming', cardType: 'compact' },
  { id: 'creator', label: 'Creator & Vlogging', cardType: 'portrait' },
  { id: 'documentary', label: 'Documentary', cardType: 'portrait' },
  { id: 'luxury', label: 'Luxury & Fashion', cardType: 'portrait' },
  { id: 'karaoke', label: 'Karaoke & Music', cardType: 'compact' },
  { id: 'experimental', label: 'Experimental', cardType: 'compact' },
];

export const ORIGINAL_TEMPLATES = [
  ...CUSTOM_CAPTION_PRESETS,
  ...MOTION_PACK_50,
  // 1. Viral & Reels (5)
  defineTemplate({
    id: 'cap-hook-punch',
    name: 'HookPunch',
    category: 'viral',
    description: 'High-impact uppercase Anton with crisp black stroke and electric yellow active punch.',
    sample: ['WAIT FOR', 'THE DROP'],
    maxChars: 24,
    activeScale: 1.08,
    style: {
      fontFamily: 'Anton', fontSize: 38, uppercase: true, textColor: '#FFFFFF', highlightColor: '#FACC15',
      outlineColor: '#000000', outlineWidth: 4, animation: 'bounce', gapEm: 0.22, posY: 76,
    },
  }),
  defineTemplate({
    id: 'cap-reels-spark',
    name: 'ReelsSpark',
    category: 'viral',
    description: 'Punchy Gabarito mixed-case hook with bright cyan emphasis and tight rhythm.',
    sample: ['Watch', 'this trick'],
    maxChars: 22,
    activeScale: 1.06,
    style: {
      fontFamily: 'Gabarito', fontSize: 34, fontWeight: 800, textColor: '#F8FAFC', highlightColor: '#22D3EE',
      outlineColor: '#090D16', outlineWidth: 3.5, animation: 'word-scale', gapEm: 0.2, posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-scroll-stopper',
    name: 'ScrollStopper',
    category: 'viral',
    description: 'Expressive Bangers comic display with fiery coral stroke and subtle tilt.',
    sample: ['NO WAY', 'IT WORKED!'],
    maxChars: 22,
    activeScale: 1.08,
    style: {
      fontFamily: 'Bangers', fontSize: 38, uppercase: true, textColor: '#FEF08A', highlightColor: '#FB7185',
      outlineColor: '#18181B', outlineWidth: 4, rotation: -2, animation: 'elastic', gapEm: 0.22, posY: 75,
    },
  }),
  defineTemplate({
    id: 'cap-velocity-pop',
    name: 'VelocityPop',
    category: 'viral',
    description: 'Obsidian rounded capsule with Poppins ExtraBold and neon-lime active word.',
    sample: ['3x Faster', 'Workflow'],
    maxChars: 26,
    style: {
      fontFamily: 'Poppins', fontSize: 30, fontWeight: 800, uppercase: true, textColor: '#FFFFFF', highlightColor: '#A3E635',
      bgColor: '#090D16', outlineWidth: 0, borderRadius: 12, animation: 'slide-up', gapEm: 0.24, posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-hype-flash',
    name: 'HypeFlash',
    category: 'viral',
    description: 'Heavy italic Montserrat uppercase with hot-pink active pop and slide entrance.',
    sample: ['BUILD IT', 'IN 60 SEC'],
    maxChars: 22,
    style: {
      fontFamily: 'Montserrat', fontSize: 33, fontWeight: 800, italic: true, uppercase: true, textColor: '#FFFFFF', highlightColor: '#F472B6',
      outlineColor: '#000000', outlineWidth: 3.5, animation: 'slide-left', gapEm: 0.22, posY: 74,
    },
  }),

  // 2. Cinematic (5)
  defineTemplate({
    id: 'cap-silver-screen',
    name: 'SilverScreen',
    category: 'cinematic',
    description: 'Classic film-grade Inter SemiBold in warm ivory with soft cinema shadow.',
    sample: ['Every frame', 'tells a story.'],
    maxChars: 38,
    style: {
      fontFamily: 'Inter', fontSize: 25, fontWeight: 600, bold: false, textColor: '#F5F5F4', highlightColor: '#F5F5F4',
      outlineColor: '#000000', outlineWidth: 1.5, animation: 'blur', animDur: 0.26, gapEm: 0.24, wordHighlight: false, posY: 86,
    },
  }),
  defineTemplate({
    id: 'cap-anamorphic',
    name: 'Anamorphic',
    category: 'cinematic',
    description: 'Wide-tracked Oswald uppercase with warm amber keyword highlight.',
    sample: ['CHAPTER ONE', 'BEGINNINGS'],
    maxChars: 32,
    style: {
      fontFamily: 'Oswald', fontSize: 29, fontWeight: 600, uppercase: true, letterSpacing: 2.2, textColor: '#E2E8F0', highlightColor: '#F59E0B',
      outlineColor: '#020617', outlineWidth: 2, animation: 'rise', animDur: 0.25, gapEm: 0.25, posY: 84,
    },
  }),
  defineTemplate({
    id: 'cap-noir-subtitle',
    name: 'NoirSubtitle',
    category: 'cinematic',
    description: 'Italic EB Garamond serif with muted silver upcoming words and crisp white spoken text.',
    sample: ['In the quiet', 'of midnight.'],
    maxChars: 36,
    style: {
      fontFamily: 'EB Garamond', fontSize: 31, fontWeight: 600, italic: true, textColor: '#FFFFFF', highlightColor: '#FFFFFF',
      upcomingColor: '#9CA3AF', outlineColor: '#000000', outlineWidth: 2, animation: 'fade', posY: 85,
    },
  }),
  defineTemplate({
    id: 'cap-golden-hour',
    name: 'GoldenHour',
    category: 'cinematic',
    description: 'Warm Fraunces serif in champagne cream with sunset-gold active emphasis.',
    sample: ['Chasing', 'the last light'],
    maxChars: 32,
    style: {
      fontFamily: 'Fraunces', fontSize: 31, fontWeight: 700, textColor: '#FEF3C7', highlightColor: '#FBBF24',
      outlineColor: '#292524', outlineWidth: 2.5, animation: 'glow', posY: 83,
    },
  }),
  defineTemplate({
    id: 'cap-director-cut',
    name: 'DirectorCut',
    category: 'cinematic',
    description: 'Clean Manrope medium on a subtle dark letterbox bar with ice-cyan emphasis.',
    sample: ['Shot on', 'location'],
    maxChars: 34,
    style: {
      fontFamily: 'Manrope', fontSize: 26, fontWeight: 500, bold: false, textColor: '#F1F5F9', highlightColor: '#38BDF8',
      bgColor: '#0B0F19', outlineWidth: 0, borderRadius: 6, animation: 'fade', posY: 86,
    },
  }),

  // 3. Modern Minimal (5)
  defineTemplate({
    id: 'cap-pure-glass',
    name: 'PureGlass',
    category: 'modern',
    description: 'Frosted obsidian glass capsule with Inter SemiBold and ice-blue highlight.',
    sample: ['Simple.', 'Clean. Fast.'],
    maxChars: 28,
    effect: 'glass',
    style: {
      fontFamily: 'Inter', fontSize: 27, fontWeight: 600, textColor: '#F8FAFC', highlightColor: '#38BDF8',
      bgColor: '#0F172A', outlineWidth: 0, borderRadius: 999, animation: 'fade', posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-nordic-line',
    name: 'NordicLine',
    category: 'modern',
    description: 'Uncluttered Inter white typography with soft mint-green keyword focus.',
    sample: ['Design with', 'clarity'],
    maxChars: 30,
    style: {
      fontFamily: 'Inter', fontSize: 28, fontWeight: 700, textColor: '#FFFFFF', highlightColor: '#4ADE80',
      outlineColor: '#0F172A', outlineWidth: 2, animation: 'fade', posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-slate-pill',
    name: 'SlatePill',
    category: 'modern',
    description: 'Deep slate pill badge with crisp Poppins text and cobalt active highlight.',
    sample: ['Shipped', 'on time'],
    maxChars: 28,
    style: {
      fontFamily: 'Poppins', fontSize: 26, fontWeight: 700, textColor: '#F8FAFC', highlightColor: '#60A5FA',
      bgColor: '#1E293B', outlineWidth: 0, borderRadius: 999, animation: 'pop', posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-paper-tag',
    name: 'PaperTag',
    category: 'modern',
    description: 'Crisp alabaster white tag with slate-900 ink and indigo active word.',
    sample: ['Minimal', 'by design'],
    maxChars: 26,
    style: {
      fontFamily: 'Montserrat', fontSize: 26, fontWeight: 700, textColor: '#0F172A', highlightColor: '#4F46E5',
      bgColor: '#F8FAFC', outlineWidth: 0, borderRadius: 10, animation: 'fade', posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-mono-clean',
    name: 'MonoClean',
    category: 'modern',
    description: 'Developer-friendly JetBrains Mono strip on dark terminal slate.',
    sample: ['npm run', 'deploy'],
    maxChars: 32,
    style: {
      fontFamily: 'JetBrains Mono', fontSize: 23, fontWeight: 600, textColor: '#E2E8F0', highlightColor: '#22D3EE',
      bgColor: '#0F172A', outlineWidth: 0, borderRadius: 8, animation: 'fade', posY: 84,
    },
  }),

  // 4. Podcast & Interview (5)
  defineTemplate({
    id: 'cap-studio-mic',
    name: 'StudioMic',
    category: 'podcast',
    description: 'Warm charcoal backing with Montserrat Bold and amber speaker-focus highlight.',
    sample: ['Here is', 'the key insight'],
    maxChars: 30,
    style: {
      fontFamily: 'Montserrat', fontSize: 28, fontWeight: 700, textColor: '#F8FAFC', highlightColor: '#FBBF24',
      bgColor: '#18181B', outlineWidth: 0, borderRadius: 10, animation: 'fade', posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-deep-dive',
    name: 'DeepDive',
    category: 'podcast',
    description: 'Left-aligned editorial Inter for long-form interview clips and key takeaways.',
    sample: ['Why founders', 'miss this step'],
    maxChars: 32,
    style: {
      fontFamily: 'Inter', fontSize: 29, fontWeight: 700, alignment: 'center', textColor: '#FFFFFF', highlightColor: '#A78BFA',
      outlineColor: '#090D16', outlineWidth: 2.5, animation: 'slide', posX: 50, posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-table-talk',
    name: 'TableTalk',
    category: 'podcast',
    description: 'Friendly rounded Nunito ExtraBold with warm coral active-word emphasis.',
    sample: ['Wait until', 'you hear this'],
    maxChars: 28,
    style: {
      fontFamily: 'Nunito', fontSize: 30, fontWeight: 800, textColor: '#FFFBEB', highlightColor: '#FB7185',
      outlineColor: '#1C1917', outlineWidth: 3, animation: 'pop', posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-clip-quote',
    name: 'ClipQuote',
    category: 'podcast',
    description: 'Distinguished Playfair Display serif for memorable podcast quotes.',
    sample: ['Focus beats', 'intensity'],
    maxChars: 28,
    style: {
      fontFamily: 'Playfair Display', fontSize: 32, fontWeight: 700, textColor: '#FEF3C7', highlightColor: '#F59E0B',
      outlineColor: '#1C1917', outlineWidth: 2.5, animation: 'fade', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-soundbite',
    name: 'Soundbite',
    category: 'podcast',
    description: 'Crisp Roboto Bold dark strip with emerald highlight for fast Q&A clips.',
    sample: ['Short answer:', 'Yes, always.'],
    maxChars: 30,
    style: {
      fontFamily: 'Roboto', fontSize: 27, fontWeight: 700, textColor: '#E2E8F0', highlightColor: '#34D399',
      bgColor: '#090D16', outlineWidth: 0, borderRadius: 8, animation: 'fade', posY: 82,
    },
  }),

  // 5. Gaming (5)
  defineTemplate({
    id: 'cap-cyber-hud',
    name: 'CyberHud',
    category: 'gaming',
    description: 'Neon Bungee display with electric cyan glow and magenta outline.',
    sample: ['CLUTCH', 'VICTORY!'],
    maxChars: 20,
    effect: 'neon',
    style: {
      fontFamily: 'Bungee', fontSize: 31, uppercase: true, textColor: '#22D3EE', highlightColor: '#F43F5E',
      outlineColor: '#1E1B4B', outlineWidth: 4, animation: 'glitch', posY: 76,
    },
  }),
  defineTemplate({
    id: 'cap-pixel-arcade',
    name: 'PixelArcade',
    category: 'gaming',
    description: 'Retro VT323 arcade CRT green terminal frame with crisp white active pulse.',
    sample: ['LEVEL UP', '+500 XP'],
    maxChars: 26,
    effect: 'neon',
    style: {
      fontFamily: 'VT323', fontSize: 34, fontWeight: 400, bold: false, textColor: '#00FF66', highlightColor: '#FFFFFF',
      bgColor: '#070B12', outlineWidth: 0, borderRadius: 6, animation: 'glow', posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-boss-drop',
    name: 'BossDrop',
    category: 'gaming',
    description: 'Righteous retro-futuristic display with acid-yellow active highlight.',
    sample: ['FINAL BOSS', 'DEFEATED'],
    maxChars: 24,
    effect: 'neon',
    style: {
      fontFamily: 'Righteous', fontSize: 33, textColor: '#E9D5FF', highlightColor: '#FDE047',
      outlineColor: '#3B0764', outlineWidth: 3.5, animation: 'pop', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-speedrun',
    name: 'Speedrun',
    category: 'gaming',
    description: 'High-speed italic Inter uppercase with crimson & ice-cyan split energy.',
    sample: ['WORLD', 'RECORD!'],
    maxChars: 22,
    style: {
      fontFamily: 'Inter', fontSize: 34, fontWeight: 800, italic: true, uppercase: true, textColor: '#FFFFFF', highlightColor: '#38BDF8',
      outlineColor: '#BE123C', outlineWidth: 3.5, animation: 'slide', posY: 76,
    },
  }),
  defineTemplate({
    id: 'cap-loot-box',
    name: 'LootBox',
    category: 'gaming',
    description: 'Rounded Comfortaa neon-pink & cyan capsule for stream highlights.',
    sample: ['LEGENDARY', 'LOOT!'],
    maxChars: 24,
    effect: 'neon',
    style: {
      fontFamily: 'Comfortaa', fontSize: 30, fontWeight: 700, textColor: '#FF4DCA', highlightColor: '#22D3EE',
      bgColor: '#090014', outlineColor: '#000000', outlineWidth: 2, borderRadius: 14, animation: 'pop', posY: 78,
    },
  }),

  // 6. Creator & Vlogging (5)
  defineTemplate({
    id: 'cap-daily-vlog',
    name: 'DailyVlog',
    category: 'creator',
    description: 'Expressive Caveat handwritten script with sunny yellow emphasis.',
    sample: ['Morning', 'coffee run!'],
    maxChars: 26,
    style: {
      fontFamily: 'Caveat', fontSize: 38, fontWeight: 700, textColor: '#FFFFFF', highlightColor: '#FDE047',
      outlineColor: '#1C1917', outlineWidth: 2.5, animation: 'pop', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-desi-story',
    name: 'DesiStory',
    category: 'creator',
    description: 'Kalam handwritten font crafted for Hindi, Hinglish & bilingual storytelling.',
    sample: ['Aaj ka', 'vlog dekho!'],
    maxChars: 26,
    style: {
      fontFamily: 'Kalam', fontSize: 33, fontWeight: 700, textColor: '#FFFBEB', highlightColor: '#FB923C',
      outlineColor: '#292524', outlineWidth: 3, animation: 'pop', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-sunny-pop',
    name: 'SunnyPop',
    category: 'creator',
    description: 'Bright butter-yellow capsule with dark ink and hot-pink active pop.',
    sample: ['Best day', 'ever!'],
    maxChars: 24,
    style: {
      fontFamily: 'Poppins', fontSize: 28, fontWeight: 700, textColor: '#111827', highlightColor: '#EC4899',
      bgColor: '#FEF08A', outlineWidth: 0, borderRadius: 12, animation: 'pop', posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-street-style',
    name: 'StreetStyle',
    category: 'creator',
    description: 'Characterful Bricolage Grotesque 800 with mint-green & coral energy.',
    sample: ['Check out', 'this spot'],
    maxChars: 26,
    style: {
      fontFamily: 'Bricolage Grotesque', fontSize: 32, fontWeight: 800, textColor: '#F8FAFC', highlightColor: '#34D399',
      outlineColor: '#0F172A', outlineWidth: 3.5, animation: 'slide', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-travel-log',
    name: 'TravelLog',
    category: 'creator',
    description: 'Retro Lobster script with sky-blue highlight for travel reels.',
    sample: ['Sunset in', 'Manali'],
    maxChars: 24,
    style: {
      fontFamily: 'Lobster', fontSize: 34, fontWeight: 400, bold: false, textColor: '#FEF9C3', highlightColor: '#38BDF8',
      outlineColor: '#0C4A6E', outlineWidth: 2.5, animation: 'fade', posY: 78,
    },
  }),

  // 7. Documentary (5)
  defineTemplate({
    id: 'cap-archive-press',
    name: 'ArchivePress',
    category: 'documentary',
    description: 'Antique IM Fell English print serif in archival parchment & gold.',
    sample: ['Recorded in', '1994'],
    maxChars: 34,
    style: {
      fontFamily: 'IM Fell English', fontSize: 31, fontWeight: 400, bold: false, textColor: '#FEF3C7', highlightColor: '#FBBF24',
      outlineColor: '#1C1917', outlineWidth: 2.5, animation: 'fade', posY: 84,
    },
  }),
  defineTemplate({
    id: 'cap-field-notes',
    name: 'FieldNotes',
    category: 'documentary',
    description: 'Left-aligned Lora editorial serif on subtle dark backing strip.',
    sample: ['Observation', 'Log #04'],
    maxChars: 34,
    style: {
      fontFamily: 'Lora', fontSize: 27, fontWeight: 600, alignment: 'center', textColor: '#F8FAFC', highlightColor: '#F59E0B',
      bgColor: '#0F172A', outlineWidth: 0, borderRadius: 6, animation: 'fade', posX: 50, posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-chronicle',
    name: 'Chronicle',
    category: 'documentary',
    description: 'Broadcast-standard Roboto lower-third caption bar with warm amber highlight.',
    sample: ['According to', 'new data'],
    maxChars: 36,
    style: {
      fontFamily: 'Roboto', fontSize: 25, fontWeight: 700, textColor: '#E2E8F0', highlightColor: '#FACC15',
      bgColor: '#090D16', outlineWidth: 0, borderRadius: 4, animation: 'fade', posY: 86,
    },
  }),
  defineTemplate({
    id: 'cap-truth-lens',
    name: 'TruthLens',
    category: 'documentary',
    description: 'High-legibility Manrope narration on clean slate obsidian band.',
    sample: ['Behind the', 'headlines'],
    maxChars: 34,
    style: {
      fontFamily: 'Manrope', fontSize: 26, fontWeight: 700, textColor: '#FFFFFF', highlightColor: '#38BDF8',
      bgColor: '#111827', outlineWidth: 0, borderRadius: 8, animation: 'fade', posY: 84,
    },
  }),
  defineTemplate({
    id: 'cap-atlas-wide',
    name: 'AtlasWide',
    category: 'documentary',
    description: 'Tall condensed Bebas Neue uppercase for documentary chapter titles.',
    sample: ['THE HIDDEN', 'HISTORY'],
    maxChars: 32,
    style: {
      fontFamily: 'Bebas Neue', fontSize: 38, uppercase: true, letterSpacing: 1.8, textColor: '#FFFFFF', highlightColor: '#22D3EE',
      outlineColor: '#000000', outlineWidth: 3, animation: 'fade', posY: 80,
    },
  }),

  // 8. Luxury & Fashion (5)
  defineTemplate({
    id: 'cap-vogue-serif',
    name: 'VogueSerif',
    category: 'luxury',
    description: 'Editorial italic Playfair Display in champagne cream with rose-gold accent.',
    sample: ['Autumn', 'Collection'],
    maxChars: 26,
    style: {
      fontFamily: 'Playfair Display', fontSize: 34, fontWeight: 700, italic: true, textColor: '#F6EFE2', highlightColor: '#FDA4AF',
      outlineColor: '#1C1917', outlineWidth: 1.5, animation: 'glow', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-atelier',
    name: 'Atelier',
    category: 'luxury',
    description: 'Wide-spaced Montserrat uppercase in ivory white with warm bronze highlight.',
    sample: ['CRAFTED', 'BY HAND'],
    maxChars: 28,
    style: {
      fontFamily: 'Montserrat', fontSize: 25, fontWeight: 600, bold: false, uppercase: true, letterSpacing: 3, textColor: '#FAF5EE', highlightColor: '#D97706',
      outlineColor: '#090D16', outlineWidth: 1.5, animation: 'fade', posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-maison-noir',
    name: 'MaisonNoir',
    category: 'luxury',
    description: 'Deep obsidian badge with Fraunces serif and pure gold active word.',
    sample: ['Limited', 'Edition'],
    maxChars: 26,
    style: {
      fontFamily: 'Fraunces', fontSize: 30, fontWeight: 700, textColor: '#FAF5EE', highlightColor: '#FBBF24',
      bgColor: '#09090B', outlineWidth: 0, borderRadius: 4, animation: 'fade', posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-silk-editorial',
    name: 'SilkEditorial',
    category: 'luxury',
    description: 'Delicate italic EB Garamond with soft pearl finish and zero harsh stroke.',
    sample: ['Timeless', 'silhouette'],
    maxChars: 28,
    style: {
      fontFamily: 'EB Garamond', fontSize: 33, fontWeight: 600, italic: true, textColor: '#FFFFFF', highlightColor: '#FDE68A',
      outlineColor: '#000000', outlineWidth: 1, animation: 'glow', posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-runway-bold',
    name: 'RunwayBold',
    category: 'luxury',
    description: 'Center-framed Bebas Neue runway masthead with ice-silver active highlight.',
    sample: ['PARIS', 'BACKSTAGE'],
    maxChars: 28,
    style: {
      fontFamily: 'Bebas Neue', fontSize: 40, uppercase: true, letterSpacing: 2.5, position: 'center', posY: 50,
      textColor: '#FFFFFF', highlightColor: '#93C5FD', outlineColor: '#000000', outlineWidth: 2.5, animation: 'pop',
    },
  }),

  // 9. Karaoke & Music (5)
  defineTemplate({
    id: 'cap-stage-light',
    name: 'StageLight',
    category: 'karaoke',
    description: 'Lyrics-style Inter ExtraBold: silver upcoming words light up cyan on beat.',
    sample: ['Turn up', 'the sound'],
    maxChars: 26,
    activeScale: 1.07,
    style: {
      fontFamily: 'Inter', fontSize: 31, fontWeight: 800, textColor: '#FFFFFF', highlightColor: '#22D3EE',
      upcomingColor: '#94A3B8', outlineColor: '#020617', outlineWidth: 3, animation: 'karaoke', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-neon-beat',
    name: 'NeonBeat',
    category: 'karaoke',
    description: 'Uppercase Poppins karaoke with hot-pink active beat bounce.',
    sample: ['FEEL THE', 'RHYTHM'],
    maxChars: 24,
    activeScale: 1.08,
    style: {
      fontFamily: 'Poppins', fontSize: 31, fontWeight: 800, uppercase: true, textColor: '#FFFFFF', highlightColor: '#F43F5E',
      upcomingColor: '#CBD5E1', outlineColor: '#090D16', outlineWidth: 3.5, animation: 'karaoke', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-acoustic',
    name: 'Acoustic',
    category: 'karaoke',
    description: 'Warm Lora lyric subtitle transitioning from stone grey to golden glow.',
    sample: ['Singing', 'along tonight'],
    maxChars: 30,
    style: {
      fontFamily: 'Lora', fontSize: 30, fontWeight: 600, textColor: '#FFFBEB', highlightColor: '#FACC15',
      upcomingColor: '#A8A29E', outlineColor: '#1C1917', outlineWidth: 2.5, animation: 'karaoke', posY: 82,
    },
  }),
  defineTemplate({
    id: 'cap-bass-drop',
    name: 'BassDrop',
    category: 'karaoke',
    description: 'Dark pill Anton karaoke lighting up neon green on every bass hit.',
    sample: ['DROP THE', 'BASS NOW'],
    maxChars: 24,
    activeScale: 1.08,
    style: {
      fontFamily: 'Anton', fontSize: 34, uppercase: true, textColor: '#FFFFFF', highlightColor: '#4ADE80',
      upcomingColor: '#94A3B8', bgColor: '#090D16', outlineWidth: 0, borderRadius: 10, animation: 'karaoke', posY: 78,
    },
  }),
  defineTemplate({
    id: 'cap-synth-wave',
    name: 'SynthWave',
    category: 'karaoke',
    description: 'Righteous retro-synth karaoke shifting from lavender to electric cyan.',
    sample: ['Midnight', 'neon drive'],
    maxChars: 26,
    effect: 'neon',
    style: {
      fontFamily: 'Righteous', fontSize: 31, textColor: '#F5F3FF', highlightColor: '#22D3EE',
      upcomingColor: '#C4B5FD', outlineColor: '#1E1B4B', outlineWidth: 3, animation: 'karaoke', posY: 78,
    },
  }),

  // 10. Experimental (5)
  defineTemplate({
    id: 'cap-brutalist-box',
    name: 'BrutalistBox',
    category: 'experimental',
    description: 'Hard-edged acid-lime neo-brutalist block with sharp offset shadow.',
    sample: ['BREAK', 'THE RULES'],
    maxChars: 24,
    effect: 'brutal',
    style: {
      fontFamily: 'Anton', fontSize: 32, uppercase: true, textColor: '#052E16', highlightColor: '#000000',
      bgColor: '#A3E635', outlineWidth: 0, borderRadius: 2, animation: 'pop', posY: 76,
    },
  }),
  defineTemplate({
    id: 'cap-prism-gradient',
    name: 'PrismGradient',
    category: 'experimental',
    description: 'Bricolage Grotesque 800 with tri-color prism gradient highlight.',
    sample: ['Pure', 'Spectrum'],
    maxChars: 24,
    effect: 'gradient',
    style: {
      fontFamily: 'Bricolage Grotesque', fontSize: 35, fontWeight: 800, textColor: '#FFFFFF', highlightColor: '#F472B6',
      outlineColor: '#090D16', outlineWidth: 2, animation: 'elastic', gapEm: 0.22, posY: 76,
    },
  }),
  defineTemplate({
    id: 'cap-matrix-code',
    name: 'MatrixCode',
    category: 'experimental',
    description: 'Italic JetBrains Mono terminal card in phosphor green & cyan.',
    sample: ['> init', 'capary_v2'],
    maxChars: 28,
    effect: 'neon',
    style: {
      fontFamily: 'JetBrains Mono', fontSize: 25, fontWeight: 700, italic: true, textColor: '#22C55E', highlightColor: '#22D3EE',
      bgColor: '#0D1117', outlineWidth: 0, borderRadius: 6, animation: 'typewriter', staggerMs: 70, gapEm: 0.2, posY: 80,
    },
  }),
  defineTemplate({
    id: 'cap-comic-boom',
    name: 'ComicBoom',
    category: 'experimental',
    description: 'Tilted Bangers comic sticker badge with bright yellow & crimson stroke.',
    sample: ['BAM!', 'INSTANT HIT'],
    maxChars: 22,
    style: {
      fontFamily: 'Bangers', fontSize: 38, uppercase: true, textColor: '#FACC15', highlightColor: '#FFFFFF',
      outlineColor: '#DC2626', outlineWidth: 4, rotation: 2.5, animation: 'rotate', gapEm: 0.22, posY: 74,
    },
  }),
  defineTemplate({
    id: 'cap-holo-glitch',
    name: 'HoloGlitch',
    category: 'experimental',
    description: 'Oswald uppercase with chromatic red/cyan split-channel glitch aesthetic.',
    sample: ['SIGNAL', 'OVERRIDE'],
    maxChars: 24,
    effect: 'glitch',
    style: {
      fontFamily: 'Oswald', fontSize: 34, fontWeight: 700, uppercase: true, textColor: '#FFFFFF', highlightColor: '#22D3EE',
      outlineColor: '#F43F5E', outlineWidth: 3, animation: 'glitch', effect: 'rgb', gapEm: 0.22, posY: 76,
    },
  }),
];
