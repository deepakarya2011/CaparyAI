import { ORIGINAL_TEMPLATES, TEMPLATE_CATEGORIES } from './definitions/categoryPacks';

export { ORIGINAL_TEMPLATES, TEMPLATE_CATEGORIES };

export const TEMPLATE_BY_ID = Object.fromEntries(ORIGINAL_TEMPLATES.map((t) => [t.id, t]));

export const FILTER_PILLS = [
  { id: 'all', label: 'All' },
  ...TEMPLATE_CATEGORIES.map((c) => ({ id: c.id, label: c.label })),
  { id: 'favorites', label: '★ Fav' },
  { id: 'recent', label: 'Recent' },
  { id: 'custom', label: 'Custom' },
];

export function searchTemplates(pool, query) {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return pool;
  return pool.filter(
    (t) =>
      t.name.toLowerCase().includes(q) ||
      t.category.toLowerCase().includes(q) ||
      (t.description || '').toLowerCase().includes(q) ||
      (t.style?.fontFamily || '').toLowerCase().includes(q),
  );
}
