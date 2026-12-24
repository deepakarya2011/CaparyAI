/**
 * Independent IndexedDB-backed Template Management System for CaparyAI v1.
 * Supports Favorites, Recently Used, and Custom Template Save / Rename / Overwrite / Delete.
 */
import { validateCustomTemplateName } from './templateUtils';

// Keep the existing database key so users retain saved templates and favorites after rebranding.
const DB_NAME = 'caparyai-v2-templates';
const DB_VERSION = 1;
const STORE_FAVS = 'favorites';
const STORE_RECENT = 'recent';
const STORE_CUSTOM = 'user_templates';
const MAX_RECENT = 12;
const MAX_CUSTOM = 40;

function openTemplatesDb() {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      resolve(null);
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_FAVS)) db.createObjectStore(STORE_FAVS, { keyPath: 'id' });
      if (!db.objectStoreNames.contains(STORE_RECENT)) db.createObjectStore(STORE_RECENT, { keyPath: 'id' });
      if (!db.objectStoreNames.contains(STORE_CUSTOM)) db.createObjectStore(STORE_CUSTOM, { keyPath: 'id' });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function idbReadAll(storeName) {
  const db = await openTemplatesDb();
  if (!db) return [];
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, 'readonly');
    const req = tx.objectStore(storeName).getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

async function idbPut(storeName, record) {
  const db = await openTemplatesDb();
  if (!db) return;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, 'readwrite');
    tx.objectStore(storeName).put(record);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function idbDelete(storeName, id) {
  const db = await openTemplatesDb();
  if (!db) return;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, 'readwrite');
    tx.objectStore(storeName).delete(id);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

class TemplateManagementStore {
  constructor() {
    this.favorites = new Set();
    this.recent = [];
    this.customTemplates = [];
    this.listeners = new Set();
    this.hydrated = false;
  }

  subscribe(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  emit() {
    const snap = this.snapshot();
    for (const fn of this.listeners) fn(snap);
  }

  snapshot() {
    return {
      favorites: new Set(this.favorites),
      recent: [...this.recent],
      customTemplates: [...this.customTemplates],
    };
  }

  async hydrate() {
    if (this.hydrated) return this.snapshot();
    try {
      const [favRows, recentRows, customRows] = await Promise.all([
        idbReadAll(STORE_FAVS),
        idbReadAll(STORE_RECENT),
        idbReadAll(STORE_CUSTOM),
      ]);
      this.favorites = new Set(favRows.map((r) => r.id));
      this.recent = recentRows.sort((a, b) => (b.usedAt || 0) - (a.usedAt || 0)).map((r) => r.id);
      this.customTemplates = customRows.sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
      this.hydrated = true;
      this.emit();
    } catch {
      this.hydrated = true;
    }
    return this.snapshot();
  }

  async toggleFavorite(id) {
    if (this.favorites.has(id)) {
      this.favorites.delete(id);
      this.emit();
      await idbDelete(STORE_FAVS, id).catch(() => {});
    } else {
      this.favorites.add(id);
      this.emit();
      await idbPut(STORE_FAVS, { id, createdAt: Date.now() }).catch(() => {});
    }
  }

  async recordRecent(id) {
    this.recent = [id, ...this.recent.filter((x) => x !== id)].slice(0, MAX_RECENT);
    this.emit();
    await idbPut(STORE_RECENT, { id, usedAt: Date.now() }).catch(() => {});
  }

  async saveCustomTemplate(name, parentTemplateId, captionStyle) {
    const err = validateCustomTemplateName(name);
    if (err) throw new Error(err);
    if (this.customTemplates.length >= MAX_CUSTOM) {
      throw new Error(`Maximum of ${MAX_CUSTOM} custom templates reached.`);
    }
    const cleanName = String(name).trim();
    const id = `custom-${Date.now()}`;
    const now = Date.now();
    const record = {
      id,
      name: cleanName,
      category: 'custom',
      description: `Custom template based on ${parentTemplateId || 'CaparyAI'}`,
      parentTemplateId: parentTemplateId || null,
      isCustom: true,
      sample: ['Custom', 'Preset'],
      maxChars: 30,
      maxLines: 2,
      style: { ...captionStyle, templateId: id },
      createdAt: now,
      updatedAt: now,
    };
    this.customTemplates = [record, ...this.customTemplates];
    this.emit();
    await idbPut(STORE_CUSTOM, record).catch(() => {});
    return record;
  }

  async renameCustomTemplate(id, newName) {
    const err = validateCustomTemplateName(newName);
    if (err) throw new Error(err);
    const target = this.customTemplates.find((t) => t.id === id);
    if (!target) throw new Error('Custom template not found.');
    const updated = { ...target, name: String(newName).trim(), updatedAt: Date.now() };
    this.customTemplates = this.customTemplates.map((t) => (t.id === id ? updated : t));
    this.emit();
    await idbPut(STORE_CUSTOM, updated).catch(() => {});
    return updated;
  }

  async overwriteCustomTemplate(id, captionStyle) {
    const target = this.customTemplates.find((t) => t.id === id);
    if (!target) throw new Error('Custom template not found.');
    const updated = {
      ...target,
      style: { ...captionStyle, templateId: id },
      updatedAt: Date.now(),
    };
    this.customTemplates = this.customTemplates.map((t) => (t.id === id ? updated : t));
    this.emit();
    await idbPut(STORE_CUSTOM, updated).catch(() => {});
    return updated;
  }

  async deleteCustomTemplate(id) {
    this.customTemplates = this.customTemplates.filter((t) => t.id !== id);
    if (this.favorites.has(id)) {
      this.favorites.delete(id);
      await idbDelete(STORE_FAVS, id).catch(() => {});
    }
    this.emit();
    await idbDelete(STORE_CUSTOM, id).catch(() => {});
  }
}

export const templateManager = new TemplateManagementStore();
