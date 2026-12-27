/**
 * ============================================================
 * FURORA HAVEN AUTOMATION - FULLY AUTONOMOUS + BOT CONTROLLED (NON-DESTRUCTIVE SETUP)
 * Google Apps Script (United States Shorts/Reels System)
 * Channels: YouTube, Facebook, Instagram, TikTok
 * Mode: 1-Minute Polling Trigger (No Web App / No Webhook Needed)
 * ============================================================
 */

const FURORA_CONFIG = {
  BRAND_NAME: "Furora Haven",
  TARGET_REGIONS: "United States",
  BRAND_MOOD: "heartwarming",
  CHANNELS: {
    youtube: "https://www.youtube.com/@FuroraHaven",
    facebook: "https://www.facebook.com/furorahaven",
    instagram: "https://www.instagram.com/furora.haven/",
    tiktok: "https://www.tiktok.com/@furorahaven"
  },
  GEMINI_MODEL: "gemini-3.5-flash-lite",
  GEMINI_FALLBACK_MODELS: ["gemini-3.8-flash", "gemini-3.1-flash-lite"],
  GITHUB_REPO: "motiurinfofurora/furora-haven-bot",
  GITHUB_GENERATE_WORKFLOW: "generate_furora.yml",
  GITHUB_PUBLISH_WORKFLOW: "publish_furora.yml",
  GITHUB_ENGAGE_WORKFLOW: "engage_furora.yml",
  GITHUB_BRANCH: "main",
  QUEUE_SHEET: "Furora_Queue",
  SETTINGS_SHEET: "Furora_Settings",
  ANALYTICS_SHEET: "Furora_Analytics",
  STORY_HISTORY_SHEET: "Furora_Story_History",
  ORIGINALITY_SHEET: "Furora_Originality_Check",
  DEFAULT_DAILY_LIMIT: 2,
  MAX_DAILY_CAP: 3,
  DEFAULT_STAGGER_MINUTES: 90,
  AUTO_GEN_INTERVAL_HOURS: 8.5,
  AUTO_GEN_MIN_GAP_HOURS: 4.5,
  UPDATE_CACHE_SECONDS: 21600
};

const FURORA_HEADERS = [
  "Story ID",
  "Date Added",
  "Story Topic",
  "Content Mood",
  "Shorts Title",
  "Voiceover Script",
  "Action & Visual Prompts",
  "Pixabay Keywords",
  "AI Disclosure",
  "Status",
  "Video Status",
  "Approval Status",
  "Target Publish Slot (UTC)",
  "Release ID",
  "Video URL",
  "Telegram Video File ID",
  "Telegram Message ID",
  "YouTube Status",
  "YouTube URL",
  "Facebook Status",
  "Facebook URL",
  "Instagram Status",
  "Instagram URL",
  "TikTok Status",
  "TikTok URL",
  "Daily Slot Used",
  "Cleanup Status",
  "Last Error",
  "Creative Style",
  "Compliance Status",
  "Safety Check",
  "Originality Check",
  "Copyright Check",
  "Metadata Check",
  "Platform Preflight",
  "Compliance Issues",
  "Last Compliance Check (UTC)",
  "Last Platform Publish At (UTC)",
  "Character Dialogue",
  "Story Lock SHA256"
];

function setupFuroraSheet() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  if (!ss) throw new Error("Google Spreadsheet পাওয়া যায়নি।");

  // Persist the spreadsheet ID first so time-based triggers always open this exact file.
  PropertiesService.getScriptProperties().setProperty("FURORA_SPREADSHEET_ID", ss.getId());

  let queueSheet = ss.getSheetByName(FURORA_CONFIG.QUEUE_SHEET);
  if (!queueSheet) queueSheet = ss.insertSheet(FURORA_CONFIG.QUEUE_SHEET);
  ensureFuroraHeaders_(queueSheet, FURORA_HEADERS, "#137333");

  let settingsSheet = ss.getSheetByName(FURORA_CONFIG.SETTINGS_SHEET);
  if (!settingsSheet) settingsSheet = ss.insertSheet(FURORA_CONFIG.SETTINGS_SHEET);
  const settingsHeaders = ["Setting Key", "Setting Value", "Description"];
  ensureFuroraHeaders_(settingsSheet, settingsHeaders, "#1a73e8");

  const defaultSettings = [
    ["daily_publish_limit", String(FURORA_CONFIG.DEFAULT_DAILY_LIMIT), "দৈনিক সর্বোচ্চ কতটি ভিডিও তৈরি ও পাবলিশ হবে (২ বা ৩)"],
    ["max_daily_cap", String(FURORA_CONFIG.MAX_DAILY_CAP), "দৈনিক হার্ড ক্যাপ (সর্বোচ্চ ৩)"],
    ["auto_generate_daily", "ON", "ON থাকলে Originality Gate পাস করা গল্প থেকে ভিডিও তৈরি হবে"],
    ["auto_publish_mode", "OFF", "নিরাপত্তার জন্য OFF রাখুন; অনুমোদন ছাড়া প্রকাশ নয়"],
    ["stagger_minutes", String(FURORA_CONFIG.DEFAULT_STAGGER_MINUTES), "প্ল্যাটফর্মগুলোর মাঝে প্রকাশের বিরতি (মিনিট)"],
    ["preferred_mood", "heartwarming", "Furora Haven-এর স্থায়ী Brand Mood"],
    ["brand_mood", "heartwarming", "স্থায়ী মূল আবেগ"],
    ["creative_style_rotation", "Heartwarming Bond,Playful Entertainment,Curious Surprise,Emotional Connection", "গল্পের বৈচিত্র্যের জন্য Creative Style"],
    ["peak_windows_utc", "14:00,18:30,22:30", "US audience-এর পরীক্ষামূলক পিক উইন্ডো (UTC)"],
    ["asset_rights_confirmation", "NOT_CONFIRMED", "সব ব্যবহৃত assets-এর অধিকার যাচাই না হওয়া পর্যন্ত NOT_CONFIRMED রাখুন"]
  ];
  const settingsMap = getFuroraHeaderMap_(settingsSheet);
  const keyCol = settingsMap["Setting Key"], valueCol = settingsMap["Setting Value"], descCol = settingsMap["Description"];
  if (!keyCol || !valueCol || !descCol) throw new Error("Furora_Settings-এর প্রয়োজনীয় header পাওয়া যায়নি।");
  const existingKeys = {};
  if (settingsSheet.getLastRow() > 1) {
    settingsSheet.getRange(2, keyCol, settingsSheet.getLastRow() - 1, 1).getValues()
      .forEach(r => { const k = String(r[0] || "").trim(); if (k) existingKeys[k] = true; });
  }
  defaultSettings.forEach(row => {
    if (!existingKeys[row[0]]) {
      const newRow = new Array(settingsSheet.getLastColumn()).fill("");
      newRow[keyCol - 1] = row[0];
      newRow[valueCol - 1] = row[1];
      newRow[descCol - 1] = row[2];
      settingsSheet.appendRow(newRow);
    }
  });

  let analyticsSheet = ss.getSheetByName(FURORA_CONFIG.ANALYTICS_SHEET);
  if (!analyticsSheet) analyticsSheet = ss.insertSheet(FURORA_CONFIG.ANALYTICS_SHEET);
  ensureFuroraHeaders_(analyticsSheet, [
    "Updated At (UTC)", "Platform", "Story ID / Ref", "Top Performing Pattern",
    "Views & Retention", "Shares & Saves", "Best Time Window (UTC)",
    "Incoming Comment", "Auto-Reply Status", "Telegram Alert & Note"
  ], "#37474f");

  ensureFuroraOriginalitySheets_(ss);
  getFuroraClipQueueSheet_();
  Logger.log("Furora Haven sheets initialized/migrated non-destructively. Existing rows and settings were preserved.");
}
/**
 * Ensure required columns exist without losing data.
 * Duplicate headers are merged only when their populated cells are identical or one side is blank.
 * Conflicting values stop the migration before any sheet cells are changed.
 */
/**
 * One-time operational reset with an automatic full-spreadsheet backup.
 * Keeps all duplicate-prevention archives and credentials/triggers intact.
 * Run manually only after reviewing the backup URL in the execution log.
 */
function resetFuroraOperationalData() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  if (!ss) throw new Error("Google Spreadsheet পাওয়া যায়নি; reset বাতিল।");
  const requiredSheets = [
    FURORA_CONFIG.QUEUE_SHEET, FURORA_CONFIG.SETTINGS_SHEET,
    FURORA_CONFIG.ANALYTICS_SHEET, FURORA_CONFIG.STORY_HISTORY_SHEET,
    FURORA_CONFIG.ORIGINALITY_SHEET
  ];
  const missing = requiredSheets.filter(name => !ss.getSheetByName(name));
  if (missing.length) {
    throw new Error("Reset-এর আগে প্রয়োজনীয় sheet অনুপস্থিত: " + missing.join(", ") +
      ". আগে setupFuroraSheet() সফলভাবে চালান; কোনো ডেটা পরিবর্তন করা হয়নি।");
  }
  const clipPreflight = ss.getSheetByName("Furora_Clip_Queue");
  if (clipPreflight && !getFuroraHeaderMap_(clipPreflight)["Telegram File Unique ID"]) {
    throw new Error("Clip Queue-তে Telegram File Unique ID header নেই; reset-এর আগে এটি ঠিক করতে হবে। কোনো ডেটা পরিবর্তন করা হয়নি।");
  }

  // Backup must succeed before any archive backfill or destructive clearing.
  const stamp = Utilities.formatDate(new Date(), "UTC", "yyyyMMdd-HHmmss");
  const backup = DriveApp.getFileById(ss.getId()).makeCopy("Furora Haven FULL BACKUP before reset " + stamp);
  if (!backup || !backup.getId()) throw new Error("পূর্ণ Spreadsheet backup তৈরি হয়নি; reset বাতিল।");
  Logger.log("FULL BACKUP CREATED: " + backup.getUrl());

  // Preserve every accepted/legacy story in the permanent originality archive
  // before clearing the operational Queue.
  // Keep the existing Story History archive as-is during reset. Queue backfill is
  // intentionally skipped: legacy Queue headers may be incomplete, and the Queue
  // is being cleared below. Normal setup still performs backfill after schema setup.
  ensureFuroraOriginalitySheets_(ss, true);
  SpreadsheetApp.flush();

  const queue = ss.getSheetByName(FURORA_CONFIG.QUEUE_SHEET);
  const queueLastRow = queue.getLastRow();
  const queueLastCol = queue.getLastColumn();
  if (queueLastRow > 1) queue.getRange(2, 1, queueLastRow - 1, queueLastCol).clearContent();

  // Remove duplicate header labels only after Queue rows are archived and cleared.
  // Keep the first (canonical) Story Lock SHA256 column; do not delete any columns.
  const qHeaders = queue.getRange(1, 1, 1, Math.max(queueLastCol, 1)).getValues()[0].map(v => String(v || "").trim());
  const seenHeaders = {};
  qHeaders.forEach((header, index) => {
    if (!header) return;
    if (seenHeaders[header]) {
      queue.getRange(1, index + 1, Math.max(queueLastRow, 1), 1).clearContent();
    } else {
      seenHeaders[header] = index + 1;
    }
  });

  // Clear temporary analytics and rejected-candidate audit logs; neither is
  // consulted as a duplicate archive. Accepted stories remain in Story History.
  [FURORA_CONFIG.ANALYTICS_SHEET, FURORA_CONFIG.ORIGINALITY_SHEET].forEach(name => {
    const sh = ss.getSheetByName(name);
    if (sh.getLastRow() > 1) sh.getRange(2, 1, sh.getLastRow() - 1, sh.getLastColumn()).clearContent();
  });

  // Clip intake keeps only Telegram's stable file_unique_id values for duplicate
  // blocking. Batch/status/approval fields are reset for a clean operational queue.
  const clip = ss.getSheetByName("Furora_Clip_Queue");
  const clipLastRow = clip ? clip.getLastRow() : 0;
  const clipLastCol = clip ? clip.getLastColumn() : 0;
  const clipMap = clip ? getFuroraHeaderMap_(clip) : {};
  const uniqueCol = clipMap["Telegram File Unique ID"] || 0;
  const seenFileIds = {};
  if (clip && clipLastRow > 1) {
    const ids = clip.getRange(2, uniqueCol, clipLastRow - 1, 1).getValues();
    for (let i = 0; i < ids.length; i++) {
      const value = String(ids[i][0] || "").trim();
      if (value && seenFileIds[value]) clip.getRange(i + 2, uniqueCol).clearContent();
      else if (value) seenFileIds[value] = true;
    }
    for (let col = 1; col <= clipLastCol; col++) {
      if (col !== uniqueCol) clip.getRange(2, col, clipLastRow - 1, 1).clearContent();
    }
  }

  // Reset editable settings to safe defaults; keep Script Properties (tokens,
  // spreadsheet ID, Telegram offset) and installed triggers untouched.
  const settings = ss.getSheetByName(FURORA_CONFIG.SETTINGS_SHEET);
  if (settings.getLastRow() > 1) settings.getRange(2, 1, settings.getLastRow() - 1, settings.getLastColumn()).clearContent();

  const props = PropertiesService.getScriptProperties();
  const allProps = props.getProperties();
  Object.keys(allProps).forEach(key => {
    if (key.indexOf("FH_CLIP_BATCH_") === 0 || key.indexOf("FH_CLIP_DISPATCHED_") === 0 ||
        key === "FURORA_LAST_SCHEDULED_GENERATE_DISPATCH_MS" ||
        key === "FURORA_LAST_SCHEDULED_PUBLISH_DISPATCH_MS" ||
        key === "FURORA_LAST_TICK_MS") props.deleteProperty(key);
  });

  // Recreate default settings and validate the complete sheet schema.
  setupFuroraSheet();
  Logger.log("RESET COMPLETE. Preserved: Furora_Story_History, Furora_Visual_Fingerprints, Telegram file_unique_id archive, Script Properties and triggers. Backup: " + backup.getUrl());
  return { backupUrl: backup.getUrl(), preserved: ["Furora_Story_History", "Furora_Visual_Fingerprints", "Furora_Clip_Queue: Telegram File Unique ID only", "Script Properties", "Automation triggers"] };
}

function ensureFuroraHeaders_(sheet, requiredHeaders, headerColor) {
  if (!sheet) throw new Error("Sheet পাওয়া যায়নি।");
  const required = (requiredHeaders || []).map(h => String(h || "").trim()).filter(Boolean);
  if (!required.length) throw new Error("Required header list খালি।");
  if (sheet.getLastRow() === 0 || sheet.getLastColumn() === 0) {
    sheet.getRange(1, 1, 1, required.length).setValues([required]);
  } else {
    const width = Math.max(sheet.getLastColumn(), 1);
    const existing = sheet.getRange(1, 1, 1, width).getValues()[0].map(h => String(h || "").trim());
    const headerGroups = {};
    existing.forEach((h, i) => {
      if (!h) return;
      if (!headerGroups[h]) headerGroups[h] = [];
      headerGroups[h].push(i + 1);
    });

    if (!Object.keys(headerGroups).length && sheet.getLastRow() > 1) {
      throw new Error("শীট '" + sheet.getName() + "'-এ প্রথম সারিতে কোনো header নেই কিন্তু নিচে ডেটা আছে। নিরাপত্তার জন্য স্বয়ংক্রিয় migration বন্ধ রাখা হয়েছে; আগে header/data mapping যাচাই করুন।");
    }

    // Preflight every duplicate group before writing anything. Keep the left-most
    // column as canonical; merge a later cell only when the canonical cell is blank.
    const lastRow = sheet.getLastRow();
    const duplicatePlans = [];
    Object.keys(headerGroups).forEach(header => {
      const columns = headerGroups[header];
      if (columns.length < 2) return;
      const canonicalCol = columns[0];
      const duplicateCols = columns.slice(1);
      const canonicalValues = lastRow > 1
        ? sheet.getRange(2, canonicalCol, lastRow - 1, 1).getValues()
        : [];
      const canonicalFormulas = lastRow > 1
        ? sheet.getRange(2, canonicalCol, lastRow - 1, 1).getFormulas()
        : [];
      const sources = {};
      duplicateCols.forEach(duplicateCol => {
        const duplicateValues = lastRow > 1
          ? sheet.getRange(2, duplicateCol, lastRow - 1, 1).getValues()
          : [];
        const duplicateFormulas = lastRow > 1
          ? sheet.getRange(2, duplicateCol, lastRow - 1, 1).getFormulas()
          : [];
        for (let rowOffset = 0; rowOffset < duplicateValues.length; rowOffset++) {
          const targetValue = canonicalValues[rowOffset][0];
          const targetFormula = canonicalFormulas[rowOffset][0];
          const sourceValue = duplicateValues[rowOffset][0];
          const sourceFormula = duplicateFormulas[rowOffset][0];
          const targetHasContent = targetFormula !== "" || targetValue !== "";
          const sourceHasContent = sourceFormula !== "" || sourceValue !== "";
          if (!sourceHasContent) continue;
          if (!targetHasContent) {
            if (!sources[rowOffset]) sources[rowOffset] = duplicateCol;
            canonicalValues[rowOffset][0] = sourceValue;
            canonicalFormulas[rowOffset][0] = sourceFormula;
            continue;
          }
          const targetComparable = JSON.stringify(targetValue instanceof Date ? targetValue.toISOString() : targetValue);
          const sourceComparable = JSON.stringify(sourceValue instanceof Date ? sourceValue.toISOString() : sourceValue);
          if (targetComparable !== sourceComparable || targetFormula !== sourceFormula) {
            throw new Error(
              "শীট '" + sheet.getName() + "'-এ duplicate header '" + header +
              "'-এর ডেটা আলাদা পাওয়া গেছে (কলাম " + canonicalCol + " ও " + duplicateCol +
              ", row " + (rowOffset + 2) + ")। কোনো ডেটা পরিবর্তন করা হয়নি। দুই কলামের তথ্য যাচাই করে তারপর migration চালান।"
            );
          }
        }
      });
      duplicatePlans.push({ header: header, canonicalCol: canonicalCol, duplicateCols: duplicateCols, sources: sources });
    });

    // All duplicate groups passed preflight. Copy missing cells to the canonical
    // column, then clear only the redundant duplicate columns (never delete columns).
    duplicatePlans.forEach(plan => {
      Object.keys(plan.sources).forEach(rowOffset => {
        const rowNum = Number(rowOffset) + 2;
        sheet.getRange(rowNum, plan.sources[rowOffset]).copyTo(
          sheet.getRange(rowNum, plan.canonicalCol),
          SpreadsheetApp.CopyPasteType.PASTE_NORMAL,
          false
        );
      });
      plan.duplicateCols.forEach(col => {
        sheet.getRange(1, col, Math.max(lastRow, 1), 1).clearContent();
      });
    });

    const seen = {};
    Object.keys(headerGroups).forEach(header => {
      const canonical = headerGroups[header][0];
      seen[header] = canonical;
    });
    required.forEach(header => {
      if (!seen[header]) {
        const col = sheet.getLastColumn() + 1;
        sheet.getRange(1, col).setValue(header);
        seen[header] = col;
      }
    });
  }
  const finalWidth = sheet.getLastColumn();
  sheet.getRange(1, 1, 1, finalWidth)
    .setFontWeight("bold")
    .setBackground(headerColor || "#137333")
    .setFontColor("#ffffff")
    .setHorizontalAlignment("center")
    .setVerticalAlignment("middle")
    .setWrap(true);
  sheet.setFrozenRows(1);
  sheet.setRowHeight(1, 38);
  return getFuroraHeaderMap_(sheet);
}

function getFuroraHeaderMap_(sheet) {
  const width = Math.max(sheet.getLastColumn(), 1);
  const headers = sheet.getRange(1, 1, 1, width).getValues()[0];
  const map = {};
  headers.forEach((value, index) => {
    const name = String(value || "").trim();
    if (name) map[name] = index + 1;
  });
  return map;
}

function appendFuroraMappedRow_(sheet, record) {
  const map = getFuroraHeaderMap_(sheet);
  const width = Math.max(sheet.getLastColumn(), 1);
  const row = new Array(width).fill("");
  Object.keys(record || {}).forEach(key => {
    if (map[key]) row[map[key] - 1] = record[key];
  });
  sheet.appendRow(row);
  return sheet.getLastRow();
}

function getFuroraProp_(key) {
  const val = PropertiesService.getScriptProperties().getProperty(key);
  if (!val || !val.trim()) {
    throw new Error("Script Properties-এ " + key + " সেট করা নেই।");
  }
  return val.trim();
}

function getFuroraSpreadsheet_() {
  const props = PropertiesService.getScriptProperties();
  const savedId = props.getProperty("FURORA_SPREADSHEET_ID");
  if (savedId) return SpreadsheetApp.openById(savedId);
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  if (!ss) throw new Error("Spreadsheet পাওয়া যায়নি। প্রথমে setupFuroraSheet() চালান।");
  props.setProperty("FURORA_SPREADSHEET_ID", ss.getId());
  return ss;
}

function getQueueSheet_() {
  const sheet = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.QUEUE_SHEET);
  if (!sheet) throw new Error("Furora_Queue ট্যাব পাওয়া যায়নি।");
  return sheet;
}

function getSettingsMap_() {
  const sheet = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.SETTINGS_SHEET);
  const map = {
    daily_publish_limit: FURORA_CONFIG.DEFAULT_DAILY_LIMIT,
    max_daily_cap: FURORA_CONFIG.MAX_DAILY_CAP,
    auto_generate_daily: "ON",
    auto_publish_mode: "OFF",
    stagger_minutes: FURORA_CONFIG.DEFAULT_STAGGER_MINUTES,
    preferred_mood: "heartwarming",
    brand_mood: "heartwarming",
    creative_style_rotation: "Heartwarming Bond,Playful Entertainment,Curious Surprise,Emotional Connection",
    peak_windows_utc: "14:00,18:30,22:30"
  };
  if (!sheet || sheet.getLastRow() < 2) return map;
  const columns = getFuroraHeaderMap_(sheet);
  const keyCol = columns["Setting Key"], valueCol = columns["Setting Value"];
  if (!keyCol || !valueCol) throw new Error("Furora_Settings-এর Setting Key/Setting Value header পাওয়া যায়নি।");
  const rows = sheet.getRange(2, 1, sheet.getLastRow() - 1, sheet.getLastColumn()).getValues();
  rows.forEach(r => {
    const k = String(r[keyCol - 1] || "").trim();
    const v = String(r[valueCol - 1] || "").trim();
    if (k && v) map[k] = v;
  });
  return map;
}

function updateSetting_(key, value) {
  const sheet = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.SETTINGS_SHEET);
  if (!sheet) throw new Error("Furora_Settings ট্যাব পাওয়া যায়নি।");
  const columns = getFuroraHeaderMap_(sheet);
  const keyCol = columns["Setting Key"], valueCol = columns["Setting Value"], descCol = columns["Description"];
  if (!keyCol || !valueCol) throw new Error("Furora_Settings-এর Setting Key/Setting Value header পাওয়া যায়নি।");
  const lastRow = sheet.getLastRow();
  for (let r = 2; r <= lastRow; r++) {
    if (String(sheet.getRange(r, keyCol).getValue()).trim() === key) {
      sheet.getRange(r, valueCol).setValue(String(value));
      return;
    }
  }
  const row = new Array(Math.max(sheet.getLastColumn(), 1)).fill("");
  row[keyCol - 1] = key;
  row[valueCol - 1] = String(value);
  if (descCol) row[descCol - 1] = "Updated via Telegram Bot";
  sheet.appendRow(row);
}

function getQueueHeaderMap_(sheet) {
  const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  const map = {};
  headers.forEach((h, idx) => {
    if (h) map[String(h).trim()] = idx + 1;
  });
  return map;
}

function setQueueCells_(sheet, rowNum, updates) {
  const map = getQueueHeaderMap_(sheet);
  Object.keys(updates).forEach(col => {
    if (map[col]) {
      sheet.getRange(rowNum, map[col]).setValue(updates[col]);
    }
  });
}

function furoraStoryLockHash_(values) {
  const canonical = JSON.stringify(values.map(v => String(v == null ? "" : v).replace(/\r\n/g, "\n").replace(/\r/g, "\n")));
  const bytes = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, canonical, Utilities.Charset.UTF_8);
  return bytes.map(b => ("0" + ((b + 256) % 256).toString(16)).slice(-2)).join("");
}

function appendStoryRow_(sheet, record) {
  ensureFuroraHeaders_(sheet, FURORA_HEADERS, "#137333");
  return appendFuroraMappedRow_(sheet, record);
}

function getPublishedTodayCount_(sheet, map) {
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return 0;
  const todayUtc = Utilities.formatDate(new Date(), "UTC", "yyyy-MM-dd");
  const rows = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn()).getValues();
  let count = 0;
  rows.forEach(r => {
    const st = String(r[map["Status"] - 1] || "").trim();
    const slotUsed = String(r[map["Daily Slot Used"] - 1] || "").trim();
    if (st === "PUBLISHED" && slotUsed.startsWith(todayUtc)) {
      count++;
    }
  });
  return count;
}

// আজ (UTC) তৈরি হওয়া রো-এর সংখ্যা হিসাব করবে (পুরোনো দিনের পেন্ডিং রো দিয়ে আজকের কোটা ব্লক হবে না)
function getCreatedOrActiveTodayCount_(sheet, map) {
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return 0;
  const todayUtc = Utilities.formatDate(new Date(), "UTC", "yyyy-MM-dd");
  const rows = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn()).getValues();
  let count = 0;
  rows.forEach(r => {
    const st = String(r[map["Status"] - 1] || "").trim();
    if (st === "REJECTED") return;
    const dtVal = r[map["Date Added"] - 1];
    let addedUtc = "";
    if (dtVal instanceof Date && !isNaN(dtVal.getTime())) {
      addedUtc = Utilities.formatDate(dtVal, "UTC", "yyyy-MM-dd");
    } else if (dtVal) {
      addedUtc = String(dtVal).substring(0, 10);
    }
    if (addedUtc === todayUtc) {
      count++;
    }
  });
  return count;
}

// আগের সব টপিক ও টাইটেল সংগ্রহ করে ডুপ্লিকেট প্রতিরোধ করবে
function getExistingTopicsAndTitles_(sheet, map) {
  const list = [];
  const normSet = {};
  const seen = {};

  function addValue(value) {
    const text = String(value || "").trim();
    if (!text) return;
    const norm = text.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
    if (!norm || seen[norm]) return;
    seen[norm] = true;
    list.push(text);
    normSet[norm] = true;
  }

  // Include every row in the main Queue, regardless of publishing status.
  const lastRow = sheet.getLastRow();
  if (lastRow >= 2) {
    const rows = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn()).getValues();
    rows.forEach(r => {
      addValue(r[map["Story Topic"] - 1]);
      addValue(r[map["Shorts Title"] - 1]);
    });
  }

  // Include archive-only records too, including older/legacy stories.
  const history = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.STORY_HISTORY_SHEET);
  if (history && history.getLastRow() > 1) {
    const headers = history.getRange(1, 1, 1, history.getLastColumn()).getValues()[0].map(String);
    const hm = {};
    headers.forEach((h, i) => { hm[String(h).trim()] = i; });
    const rows = history.getRange(2, 1, history.getLastRow() - 1, history.getLastColumn()).getValues();
    rows.forEach(r => {
      addValue(r[hm["Topic"]]);
      addValue(r[hm["Title"]]);
    });
  }

  return { list: list, normSet: normSet };
}

function buildResearchContext_() {
  const sheet = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.ANALYTICS_SHEET);
  const settings = getSettingsMap_();
  let notes = [];
  if (sheet && sheet.getLastRow() > 1) {
    const rows = sheet.getRange(2, 1, sheet.getLastRow() - 1, sheet.getLastColumn()).getValues();
    rows.slice(-10).forEach(r => {
      if (r[1] || r[3]) {
        notes.push(`${r[1]}: pattern="${r[3]}", retention="${r[4]}", shares="${r[5]}", peak="${r[6]}"`);
      }
    });
  }
  return {
    mood: "heartwarming",
    brandMood: "heartwarming",
    creativeStyles: settings.creative_style_rotation,
    peakWindowsUtc: settings.peak_windows_utc,
    recentInsights: notes.join(" | ") || "Focus on heartwarming animal bonds, playful/clever natural actions, and gentle positive moments for viewers in the United States."
  };
}

function generateFuroraStory_(topicOrIdea, isAutoIdea, existingHistoryList) {
  const apiKey = getFuroraProp_("GEMINI_API_KEY");
  const ctx = buildResearchContext_();
  const recentUsed = (existingHistoryList || []).slice(-100).join(" ; ");

  const prompt =
    "You are the senior short-form animal-story creative director for Furora Haven, " +
    "creating original photorealistic vertical videos for a broad United States audience. " +
    "IMPORTANT PIPELINE ROLE: This Apps Script response is the FINAL STORY candidate. The first candidate that passes the originality gate is locked and becomes the immutable story for the video. " +
    "The Python video generator must preserve the queued topic, title, voiceover, scene prompts, keywords, creative style, and Story DNA exactly; it may select, order, trim, crop, and reframe only verified footage to illustrate that locked story. " +
    "It must never rewrite or regenerate the story to fit available footage. If a key story beat cannot be shown truthfully, stop and leave the story unchanged for retry.\n\n" +
    "CORE CREATIVE TARGET — FURORA HAVEN SIGNATURE:\n" +
    "Create a highly original, visually unforgettable, easy-to-follow animal micro-story for a broad United States audience. " +
    "The story must feel like a distinctive Furora Haven episode: animal-first, emotionally warm, visually surprising, believable, " +
    "and satisfying. Viewers should understand the central action without needing cultural knowledge or lengthy explanation. " +
    "Build a tiny complete story, not a random cute clip: a compelling visible action, a clear goal or curiosity, a meaningful " +
    "change, and a memorable payoff. Do not default to human rescue, danger, sadness, or a predictable rescue formula. " +
    "Use friendship, loyalty, playful intelligence, family bonds, curiosity, gentle humor, cooperation, unexpected animal behavior, " +
    "or a small act of kindness in fresh combinations. The animals must drive the story; humans must never become the main character.\n\n" +
    "UNITED STATES AUDIENCE FIT:\n" +
    "Write natural, conversational American English with short, vivid sentences and emotionally clear language. " +
    "Favor instantly readable visual storytelling that works with sound off as well as with narration. " +
    "Use settings familiar and visually appealing to a wide US audience when they naturally fit (backyard, porch, park, " +
    "farm, woodland trail, beach, neighborhood, lake, garden, or home), but vary settings and never force stereotypes, " +
    "regional clichés, holidays, slang, or references. Aim for share-worthy feelings such as 'I didn't expect that', " +
    "'that is so sweet', joyful surprise, admiration, relief, or gentle laughter. Do not mention trends, virality, " +
    "or popularity inside the story; do not imitate a current viral clip.\n\n" +
    "BRAND MOOD (NON-NEGOTIABLE):\n" +
    "The primary content_mood MUST ALWAYS be exactly heartwarming. Furora Haven is a heartwarming animal-story channel for viewers in the United States. Every story must leave a warm feeling through kindness, friendship, affection, loyalty, joy, tenderness, family bonds, or gentle relief. Never set content_mood to entertaining, emotional_bond, curious_surprise, or any other value.\n" +
    "CREATIVE STYLE (VARIETY WITHOUT CHANGING BRAND MOOD):\n" +
    "Choose exactly ONE creative_style for each episode: Heartwarming Bond, Playful Entertainment, Curious Surprise, or Emotional Connection. These are storytelling approaches, NOT primary moods. Playful, funny, surprising, and curious actions are welcome only when they support a heartwarming emotional payoff. Rotate styles naturally and avoid repeating the recent style/premise too often.\n\n" +
    "HOOK (MANDATORY FIRST 1-2 SECONDS):\n" +
    "Open in the middle of the most intriguing visible action. The first frame must show an animal doing something " +
    "unexpected, adorable, visually striking, or emotionally intriguing. The FIRST spoken sentence must describe that visible action immediately, " +
    "using a concrete present-tense action verb and a subject performing a visible action. It must sound like the camera has already caught the animal in motion, not like an introduction. " +
    "Never begin with a character introduction or phrases such as Meet [name], This is [name], Here is [name], Introducing [name], Once upon a time, There was, One day, In a quiet, Today we, Imagine, Welcome, or Let me tell you. " +
    "Do not introduce the animal, narrator, channel, or setting before the action begins. " +
    "No establishing shot, slow intro, logo, brand name, title card, greeting, or explanatory setup. The hook must be truthful to the story payoff, not fake bait.\n\n" +
    "STORY & RETENTION — FIXED SHORTS STANDARD: The finished video MUST be 20-24 seconds total, matching the video renderer. Design the complete story for this runtime; do not pad it with filler. " +
    "Write 30-48 spoken English words in natural American English, paced clearly, and keep narration at or below 21 seconds. Leave a short visual-only payoff; do not add repeated shots. If the premise cannot be told clearly in 20-24 seconds, simplify it rather than extending the video. " +
    "Use a clear progression: immediate hook -> meaningful complication or goal -> escalating action -> "
    "clear satisfying payoff. Introduce a new meaningful visual beat about every 2-4 seconds. End on an image or " +
    "motion that can transition naturally back to the opening for a seamless loop. Avoid repetitive beats and filler.\n\n" +
    "STRICT ANTI-REPETITION / ORIGINALITY RULES:\n" +
    "The following plot is permanently BANNED: a curious animal finds or carries a small treasure/food/flower/leaf/shell and gives, shares, or places it beside a sleepy/resting animal. Banned variants include changing only the species, object, weather, or location. Also reject any premise that is essentially a previous Furora Haven story with a new animal, prop, or background.\n" +
    "Before writing, mentally compare the proposed episode against EVERY supplied recent topic/title and the archive comparison context. Deliberately change the central action mechanic, animal roles, hook, obstacle, event sequence, reveal, setting interaction, visual signature, and emotional payoff. A new title or different species is NOT enough. Avoid repeating the same story engine, animal pairing, opening action, camera-reveal trick, or ending pattern in consecutive episodes. Rotate dogs, cats, birds, rabbits, horses, farm animals, and other suitable species naturally; do not force a species just to meet a quota.\n" +
    "TITLE VARIETY — IMPORTANT:\n" +
    "Create a distinctive title based on the actual unusual action or reveal. Do NOT repeatedly use generic title frames such as 'The Backyard ...', 'The Little ...', 'A ... Delivery Service', 'The ... Partnership', 'The Unexpected ...', or any other repeated prefix/suffix pattern. Never use the same opening 2-3 words or title grammar as a recent episode. Avoid titles that sound like a series template. Compare title wording and title structure against the archive; if it feels like a near-match, invent a new title with a different construction. The title must be specific to this episode, not a generic label.\n" +
    "Invent a concrete, specific event rather than selecting a generic template. Possible broad story engines include: a harmless chase reversal; a visible physical puzzle; a funny misunderstanding; unexpected teamwork; discovery of a natural phenomenon; reciprocal help with a visible flashback; a harmless everyday predicament; a rhythm/mimicry game; a parent-young learning moment; adapting to changing weather or water; a clever second attempt after failure; or believable play/courtship behavior. These are inspiration categories only—do not reuse their familiar stock execution. Create a fresh combination with a distinctive action viewers can recognize in the first second.\n" +
    "Every episode must have at least FOUR clearly distinctive elements among: (1) first-frame hook mechanic, (2) central animal action, (3) animal roles/relationship, (4) obstacle or conflict, (5) reveal/twist, (6) setting interaction, (7) visual signature, (8) final emotional payoff. At least TWO of these must be genuinely new compared with the closest archive stories, and the central action/event sequence must not substantially match any previous story.\n" +
    "Do not force danger, rescue, gifts, object carrying, sleeping companions, or a human intervention. Do not use fake suspense, misleading hooks, random magical behavior, impossible animal intelligence, or anthropomorphic actions. The main action must be physically visible, species-plausible, and different from simply carrying, gifting, or placing an object.\n" +
    "ANIMAL STORY VARIETY: Rotate naturally among dogs, cats, birds, rabbits, horses, farm animals, and other suitable species. " +
    "Do not repeatedly default to dogs or cats when another species offers a stronger, believable visual story. Animal-to-animal help, cooperation, protection, or reciprocal kindness is welcome when the footage can genuinely support it. " +
    "If using a reciprocal-help reveal, the earlier help must be shown as a real visual flashback using clearly identifiable same individuals; never invent the past event from narration alone. " +
    "If the footage cannot prove the relationship or sequence, tell a different truthful story instead.\n\n" +
    "VISUAL PROMPTS: Return exactly 3 independently filmable visual beats for a 20-24 second vertical short designed for limited free stock footage. Each beat must be visually understandable on its own and use common searchable behavior of the named species. " +
    "Scene 1: an immediate, truthful high-curiosity action close-up. Scene 2: a distinct, clearly visible species-plausible action. Scene 3: a warm expressive close-up or visual resolution that does not claim an unshown event. " +
    "The editor may reuse different timestamped frames from a verified clip as cinematic motion stills when footage is scarce, so keep every narration claim supportable by the verified animal and visible behavior. " +
    "Do NOT require the same identifiable individual, exact coat markings, exact location, exact prop, or continuous lighting across separate stock clips; stock footage may show different individuals of the same species. Never invent a causal sequence, contact, rescue, or payoff that footage cannot prove. " +
    "Use realistic anatomy, animal behavior, physics, and natural expressions. Keep the animal(s) as the dominant subject. " +
    "No visible human faces; if a human is essential, show only hands or a partial body. No text, subtitles, logos, " +
    "watermarks, UI, or brand marks in the story footage. Furora Haven branding is added only by the video renderer " +
    "as a subtle overlay on the final moving shot.\n\n" +
    "SAFETY & ORIGINALITY: Family-friendly and non-graphic. No blood, injury, cruelty, abuse, traps, dangerous stunts, " +
    "distress, or behavior viewers may imitate unsafely. Animals never speak human words or perform human-like dialogue; " +
    "they communicate through species-appropriate sounds and body language. Do not copy a known viral video or reuse " +
    "the same premise, animal role, reveal, setting, or emotional beat from the recent history. A different species, prop, " +
    "or location does NOT make a repeated plot original. If the concept resembles any recent 'animal gives an item to a sleepy companion' story, invent a completely different action-based premise instead.\n\n" +
    "STORY DNA (MANDATORY): Return a concise but specific story_dna object. Describe the unique animal roles, exact hook mechanic, setting, conflict, reveal, emotional payoff, and distinctive visual signature. These fields are required for the originality audit; do not leave them blank.\n\n" +
    "CHARACTER DIALOGUE (OPTIONAL): Return 0-6 short, timed fictional character-voice lines only when they genuinely improve the story. " +
    "Format each line exactly as MM:SS|speaker|short line, for example 00:08|puppy|This way! " +
    "Use simple speaker labels such as puppy, kitten, or narrator; place lines in natural pauses and keep them brief. " +
    "These are clearly fictional voice-acted lines, not real animal speech; do not describe lip-sync or human-like animal mouth movement. " +
    "If dialogue adds no value, return an empty array.\n\n" +
    "PIXABAY SEARCH SEED: Supply exactly 3 searchable 2-3 word keywords combining the primary animal species with a common, plainly visible action. Prefer one primary species for the entire short; use a second species only when ordinary, commonly filmed interaction footage is realistic. Avoid exact props, rare action combinations, multi-step cause-and-effect, and claims that unrelated stock clips show the same identifiable individual. " +
    "FOOTAGE-FIRST STORY FEASIBILITY: Design a simple visual mini-story around common searchable animal behavior (playing, walking, running, swimming, grooming, resting, looking, gentle interaction). Every narration sentence must be supportable by footage that can realistically be found in a free stock library. Do not claim a rescue, gift, promise, relationship, past event, or specific outcome unless the visible footage directly supports it. Prefer a clear hook, a natural progression, and a warm but truthful payoff without requiring a rare stunt. If the premise needs a precise prop or an unlikely action to make sense, discard it and choose a simpler premise before returning JSON. The Python visual gate remains strict and may reject clips; never invent a story that depends on footage being approved merely because the tags match. " +
    "FOOTAGE FEASIBILITY GATE — MANDATORY BEFORE YOU INVENT THE PLOT: Design the story for footage realistically discoverable in a free stock-video library such as Pixabay. Prefer commonly filmed, visually clear animal actions: running, walking, jumping, playing, chasing, swimming, splashing, grooming, stretching, looking/peeking, interacting, cuddling, eating naturally, parent-and-young behavior, or simple species-appropriate movement. Use ordinary searchable settings such as grass, park, garden, pond, beach, farm, or home. Do NOT make the plot depend on a rare prop/action combination (for example, an animal harvesting a specific crop, operating a tool, carrying a precise object to a precise destination, opening a latch, or performing a human task). Avoid requiring the same individual animal, exact prop, exact location, or multi-step causal sequence to be proven across unrelated stock clips. Originality should come from the hook, framing, sequence, visual contrast, and emotional payoff—not an unsearchable stunt. Before returning JSON, test whether at least six distinct live-action clips of the named species visibly showing the described common actions could plausibly exist in stock footage. If not, discard the premise and create a simpler footage-feasible story. This must never weaken later visual verification.\n\n" +
    "FOOTAGE TRUTH / EDITABILITY: Never design a story that depends on a rare, impossible-to-find exact action shot. Prefer simple, physically plausible actions that can be covered by real footage of the same species. If an exact action clip is unavailable, the video editor may use a genuinely relevant clip and reshape its presentation through tight cropping, reframing, clip ordering, speed adjustment within natural limits, color matching, sound design, and a clear voiceover. Editing may clarify or emphasize what the footage actually shows; it MUST NOT falsely depict a different action, species, animal identity, rescue, contact, or outcome. Never rely on unrelated species or pretend a generic clip proves a story event. If the required story beats cannot be shown honestly with available footage, fail the generation or request a newly generated scene rather than inserting unrelated clips.\n\n" +
    "CHANNEL INSIGHTS / LEARN WITHOUT COPYING: " + ctx.recentInsights + "\n" +
    "Use performance insights only to understand broad audience response (for example, clear hooks, visual progression, " +
    "emotional payoff, and shareable warmth). Never reproduce a successful episode's premise, scene sequence, title wording, " +
    "or signature visual. A high-performing pattern may inform pacing or clarity, never the actual story idea.\n" +
    (recentUsed
      ? "RECENTLY USED TOPICS/TITLES — HARD AVOID LIST: [" + recentUsed + "]\n" +
        "Do not reuse, paraphrase, remix, or make a near-neighbor of these ideas. If your first concept resembles any item, discard it and invent a different premise before returning JSON.\n"
      : "ARCHIVE NOTE: No recent topic/title list was supplied. Still create a specific, non-cliché premise and avoid stock animal-video plots.\n") +
    (isAutoIdea
      ? "Choose a fresh original story concept yourself, optimizing for immediate visual clarity, retention, and a warm payoff."
      : "Build an original story from this requested topic/idea: " + topicOrIdea) + "\n\n" +
    "Return ONLY valid JSON with exact keys and no markdown: " +
    '{"story_topic":"...","content_mood":"heartwarming","creative_style":"Heartwarming Bond|Playful Entertainment|Curious Surprise|Emotional Connection","shorts_title":"...",' +
    '"voiceover_script":"...","action_prompts":["scene 1","scene 2","scene 3"],"keywords":["kw1","kw2","kw3"],"character_dialogue":["MM:SS|speaker|short line"],' +
    '"story_dna":{"animal_roles":"...","hook_mechanic":"...","setting":"...","conflict":"...","reveal":"...","payoff":"...","visual_signature":"..."}}';

  const responseSchema = {
    type: "OBJECT",
    properties: {
      story_topic: { type: "STRING" },
      content_mood: { type: "STRING" },
      creative_style: { type: "STRING" },
      shorts_title: { type: "STRING" },
      voiceover_script: { type: "STRING" },
      action_prompts: { type: "ARRAY", minItems: 3, maxItems: 3, items: { type: "STRING", description: "One of exactly three chronological, connected visual story beats: hook, progression, payoff." } },
      keywords: { type: "ARRAY", items: { type: "STRING" } },
      character_dialogue: { type: "ARRAY", items: { type: "STRING" } },
      story_dna: {
        type: "OBJECT",
        properties: {
          animal_roles: { type: "STRING" },
          hook_mechanic: { type: "STRING" },
          setting: { type: "STRING" },
          conflict: { type: "STRING" },
          reveal: { type: "STRING" },
          payoff: { type: "STRING" },
          visual_signature: { type: "STRING" }
        },
        required: ["animal_roles", "hook_mechanic", "setting", "conflict", "reveal", "payoff", "visual_signature"]
      }
    },
    required: ["story_topic", "content_mood", "creative_style", "shorts_title", "voiceover_script", "action_prompts", "keywords", "story_dna"]
  };

  const payload = {
    contents: [{ parts: [{ text: prompt }] }],
    generationConfig: {
      responseMimeType: "application/json",
      responseSchema: responseSchema,
      temperature: 0.75,
      maxOutputTokens: 8192
    }
  };

  const models = [FURORA_CONFIG.GEMINI_MODEL]
    .concat(FURORA_CONFIG.GEMINI_FALLBACK_MODELS || [])
    .filter(Boolean);

  let rawResponseText = "";
  let successfulUrl = "";
  let successfulModel = "";
  let successfulResponseInfo = null;
  let lastErr = null;

  function parseStoryResponse_(responseBody) {
    const data = JSON.parse(responseBody);
    if (data.error) throw new Error(data.error.message || "Gemini API error");
    const candidate = data.candidates && data.candidates[0] ? data.candidates[0] : {};
    const responseParts = candidate.content && Array.isArray(candidate.content.parts)
      ? candidate.content.parts : [];
    let responseText = "";
    responseParts.forEach(part => {
      if (part.text && !part.thought) responseText += part.text;
    });
    responseText = responseText.replace(/\x60\x60\x60json/gi, "").replace(/\x60\x60\x60/g, "").trim();
    if (!responseText) {
      throw new Error("Gemini returned no usable JSON text; finishReason=" + (candidate.finishReason || "NO_TEXT"));
    }
    const parsed = JSON.parse(responseText);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed) || Object.keys(parsed).length === 0) {
      throw new Error("Gemini returned an empty or invalid story object.");
    }
    return {
      parsed: parsed,
      finishReason: candidate.finishReason || "UNKNOWN",
      responsePreview: responseText.substring(0, 900)
    };
  }

  for (let m = 0; m < models.length; m++) {
    const modelName = models[m];
    const url =
      "https://generativelanguage.googleapis.com/v1beta/models/" +
      encodeURIComponent(modelName) +
      ":generateContent?key=" +
      encodeURIComponent(apiKey);

    let ok = false;
    for (let attempt = 0; attempt <= 2; attempt++) {
      let resp;
      try {
        resp = UrlFetchApp.fetch(url, {
          method: "post",
          contentType: "application/json",
          payload: JSON.stringify(payload),
          muteHttpExceptions: true
        });
      } catch (fetchErr) {
        lastErr = new Error("Gemini (" + modelName + ") network error: " +
          String(fetchErr && fetchErr.message ? fetchErr.message : fetchErr).substring(0, 350));
        if (attempt < 2) Utilities.sleep((attempt + 1) * 1500);
        continue;
      }
      const code = resp.getResponseCode();
      rawResponseText = resp.getContentText();

      if (code === 200) {
        try {
          const candidateInfo = parseStoryResponse_(rawResponseText);
          successfulResponseInfo = candidateInfo;
          ok = true;
          successfulUrl = url;
          successfulModel = modelName;
          break;
        } catch (parseErr) {
          lastErr = new Error("Gemini (" + modelName + ") returned HTTP 200 but invalid/incomplete JSON: " +
            String(parseErr && parseErr.message ? parseErr.message : parseErr).substring(0, 350));
          // A broken 200 response is not success: move to the next configured model.
          break;
        }
      }
      lastErr = new Error("Gemini (" + modelName + ") HTTP " + code + ": " + rawResponseText.substring(0, 500));
      if (code === 408 || code === 429 || code === 500 || code === 502 || code === 503 || code === 504 || code >= 500) {
        if (attempt < 2) Utilities.sleep((attempt + 1) * 1500);
      } else {
        break;
      }
    }
    if (ok) break;
  }

  if (!rawResponseText) throw lastErr || new Error("Gemini রেসপন্স পাওয়া যায়নি।");

  if (!successfulResponseInfo) {
    throw lastErr || new Error("Gemini কোনো বৈধ JSON story response দেয়নি; কোনো গল্প Queue-তে পাঠানো হয়নি।");
  }

  let responseInfo = successfulResponseInfo;
  let parsed = responseInfo.parsed;
  let script = String(parsed.voiceover_script || parsed.voiceOverScript || parsed.voiceover || parsed.narration || "").trim();

  // A successful HTTP response can still omit the required narration. Retry once
  // with an explicit repair instruction instead of failing the Telegram request immediately.
  if (!script && successfulUrl) {
    const retryPayload = JSON.parse(JSON.stringify(payload));
    retryPayload.contents[0].parts[0].text =
      prompt + "\n\nCRITICAL OUTPUT REPAIR: Your previous response omitted voiceover_script. " +
      "Generate the COMPLETE story again. voiceover_script is REQUIRED and MUST be a non-empty natural American-English narration of about 30-48 words for a 20-24 second Short, with narration at or below 21 seconds. " +
      "Do not return an empty string, null, or omit this key. Return the complete JSON object matching the response schema.";
    const retryResp = UrlFetchApp.fetch(successfulUrl, {
      method: "post",
      contentType: "application/json",
      payload: JSON.stringify(retryPayload),
      muteHttpExceptions: true
    });
    if (retryResp.getResponseCode() === 200) {
      responseInfo = parseStoryResponse_(retryResp.getContentText());
      parsed = responseInfo.parsed;
      script = String(parsed.voiceover_script || parsed.voiceOverScript || parsed.voiceover || parsed.narration || "").trim();
    } else {
      lastErr = new Error("Gemini narration retry (" + successfulModel + ") HTTP " +
        retryResp.getResponseCode() + ": " + retryResp.getContentText().substring(0, 400));
    }
  }

  if (!script) {
    const returnedKeys = Object.keys(parsed || {}).join(", ") || "(no JSON keys)";
    throw new Error(
      "Gemini narration missing after automatic retry. Model: " + (successfulModel || "unknown") +
      "; finishReason: " + responseInfo.finishReason +
      "; returned keys: " + returnedKeys +
      "; response: " + responseInfo.responsePreview +
      (lastErr ? "; retry detail: " + lastErr.message : "")
    );
  }

  // A non-empty narration can still violate the action-first hook requirement.
  // Give Gemini one focused repair attempt before the story is saved to the queue.
  const hasWeakOpening = text => {
    const first = String(text || "").trim().split(/(?<=[.!?])\s+/)[0].toLowerCase();
    return /^(once upon a time|there was|there were|one day|in a quiet|meet\s|this is|here is|here's|introducing|welcome|let me tell you|imagine a|today we|our story begins)\b/.test(first);
  };
  if (hasWeakOpening(script)) {
    const repairPayload = JSON.parse(JSON.stringify(payload));
    repairPayload.contents[0].parts[0].text =
      prompt + "\n\nCRITICAL HOOK REPAIR: Your previous narration began with a weak introductory phrase. " +
      "Rewrite the COMPLETE story so its FIRST spoken sentence opens in the middle of a concrete, visible animal action. " +
      "Do not use Once upon a time, There was, One day, In a quiet, Meet, This is, Here is, Introducing, Today we, or Imagine. " +
      "The first sentence must show an animal actively doing something observable. Keep the same core premise, characters, continuity, emotional payoff, and truthful events. Return the complete valid JSON object.";

    // Retry transient Gemini overloads and move across configured fallback models.
    // Keep the hook gate fail-closed: only a valid, action-first repaired story is accepted.
    const repairModels = [];
    [successfulModel].concat(models).forEach(modelName => {
      if (modelName && repairModels.indexOf(modelName) === -1) repairModels.push(modelName);
    });
    const repairErrors = [];
    let repairAccepted = false;

    for (let rm = 0; rm < repairModels.length && !repairAccepted; rm++) {
      const repairModel = repairModels[rm];
      const repairUrl =
        "https://generativelanguage.googleapis.com/v1beta/models/" +
        encodeURIComponent(repairModel) +
        ":generateContent?key=" +
        encodeURIComponent(apiKey);

      for (let attempt = 0; attempt <= 2; attempt++) {
        let repairResp;
        try {
          repairResp = UrlFetchApp.fetch(repairUrl, {
            method: "post",
            contentType: "application/json",
            payload: JSON.stringify(repairPayload),
            muteHttpExceptions: true
          });
        } catch (fetchError) {
          repairErrors.push(repairModel + " fetch error: " + String(fetchError).substring(0, 250));
          break;
        }

        const repairCode = repairResp.getResponseCode();
        const repairBody = repairResp.getContentText();

        if (repairCode === 200) {
          try {
            const repairedInfo = parseStoryResponse_(repairBody);
            const repairedParsed = repairedInfo.parsed;
            const repairedScript = String(repairedParsed.voiceover_script || repairedParsed.voiceOverScript ||
              repairedParsed.voiceover || repairedParsed.narration || "").trim();

            if (repairedScript && !hasWeakOpening(repairedScript)) {
              responseInfo = repairedInfo;
              parsed = repairedParsed;
              script = repairedScript;
              successfulModel = repairModel;
              successfulUrl = repairUrl;
              repairAccepted = true;
              break;
            }

            repairErrors.push(
              repairModel + " HTTP 200 but weak/empty repaired hook; finishReason: " +
              repairedInfo.finishReason + "; opening: " + repairedScript.substring(0, 160)
            );
          } catch (parseError) {
            repairErrors.push(repairModel + " returned invalid JSON: " + String(parseError).substring(0, 250));
          }
          // A malformed or weak 200 response is not accepted; try the next model.
          break;
        }

        repairErrors.push(
          repairModel + " HTTP " + repairCode + ": " + repairBody.substring(0, 300)
        );

        if (repairCode === 429 || repairCode === 503 || repairCode >= 500) {
          if (attempt < 2) Utilities.sleep((attempt + 1) * 2000);
          else break;
        } else {
          break;
        }
      }
    }

    if (!repairAccepted) {
      throw new Error(
        "Story hook repair failed after retry/fallback. No unverified story was queued. " +
        "Models tried: " + repairModels.join(", ") + ". Details: " +
        repairErrors.join(" | ").substring(0, 1800)
      );
    }
  }

  // Fail closed: no weak or unverified narration is ever allowed into the Queue.
  if (hasWeakOpening(script)) {
    throw new Error("Story Hook Gate: narration still begins with an introductory/weak opening after repair. First sentence: " +
      String(script).trim().split(/(?<=[.!?])\s+/)[0].substring(0, 180));
  }

  const prompts = Array.isArray(parsed.action_prompts)
    ? parsed.action_prompts.map(x => String(x).trim()).filter(Boolean)
    : [];
  let keywords = Array.isArray(parsed.keywords)
    ? parsed.keywords.map(x => String(x).trim()).filter(Boolean)
    : [];

  // Repair only scene prompts; never rewrite story, narration, originality or safety decisions.
  if (prompts.length !== 3) {
    const initialCount = prompts.length;
    const sceneRepairPrompt =
      "Repair ONLY the visual scene prompt array for this existing story. Return JSON with exactly one key action_prompts containing EXACTLY 3 non-empty strings. " +
      "Scene 1 is the visible hook, Scene 2 the next causal action/complication, Scene 3 the truthful payoff. " +
      "If there are more than 3 prompts, combine overlapping beats without losing essential events. If fewer, divide existing events into three stages without inventing events. " +
      "Do not change story, narration, animal species/identity/roles, markings, location, props, outcome, safety or originality. Do not add characters, danger, rescue, contact, actions or twists. " +
      "Preserve continuity and realistic animal behavior. Return only JSON.\n" +
      "Story topic: " + String(parsed.story_topic || topicOrIdea || "") + "\nTitle: " + String(parsed.shorts_title || "") +
      "\nNarration: " + script + "\nCurrent prompts (" + initialCount + "): " + JSON.stringify(prompts);
    const sceneRepairSchema = {
      type: "OBJECT",
      properties: { action_prompts: { type: "ARRAY", minItems: 3, maxItems: 3, items: { type: "STRING" } } },
      required: ["action_prompts"]
    };
    const repairModels = [];
    [successfulModel].concat(models).forEach(name => { if (name && repairModels.indexOf(name) < 0) repairModels.push(name); });
    const repairErrors = [];
    let repaired = null;
    for (let m = 0; m < repairModels.length && !repaired; m++) {
      const model = repairModels[m];
      const repairUrl = "https://generativelanguage.googleapis.com/v1beta/models/" +
        encodeURIComponent(model) + ":generateContent?key=" + encodeURIComponent(apiKey);
      for (let attempt = 0; attempt < 2 && !repaired; attempt++) {
        try {
          const rr = UrlFetchApp.fetch(repairUrl, {
            method: "post", contentType: "application/json", muteHttpExceptions: true,
            payload: JSON.stringify({
              contents: [{ parts: [{ text: sceneRepairPrompt }] }],
              generationConfig: { responseMimeType: "application/json", responseSchema: sceneRepairSchema, temperature: 0.15, maxOutputTokens: 3072 }
            })
          });
          const code = rr.getResponseCode();
          if (code !== 200) {
            repairErrors.push(model + " HTTP " + code + ": " + rr.getContentText().substring(0, 220));
            if ((code === 408 || code === 429 || code >= 500) && attempt === 0) { Utilities.sleep(1500); continue; }
            break;
          }
          const info = parseStoryResponse_(rr.getContentText());
          const candidate = Array.isArray(info.parsed.action_prompts)
            ? info.parsed.action_prompts.map(x => String(x || "").trim()).filter(Boolean) : [];
          if (candidate.length === 3 && candidate.every(x => x.length >= 25)) {
            repaired = candidate;
            successfulModel = model;
            break;
          }
          repairErrors.push(model + " returned " + candidate.length + " usable scenes.");
          break;
        } catch (e) {
          repairErrors.push(model + " repair error: " + String(e.message || e).substring(0, 250));
          break;
        }
      }
    }
    if (!repaired) {
      throw new Error("Story structure auto-repair failed. Gemini initially returned " + initialCount +
        " scenes; exactly 3 could not be safely reconstructed. No story was queued. Repair attempts: " +
        repairErrors.join(" | ").substring(0, 1000));
    }
    prompts.splice(0, prompts.length, ...repaired);
    parsed.action_prompts = repaired;
  }
  if (prompts.length !== 3 || prompts.some(x => !x || x.length < 25)) {
    throw new Error("Story structure gate: exactly 3 meaningful connected scene prompts are required. No story was queued.");
  }
  const hasValidPixabayKeywordShape_ = list =>
    Array.isArray(list) && list.length === 3 && list.every(k => {
      const value = String(k || "").trim();
      const count = value.split(/\s+/).filter(Boolean).length;
      return count >= 2 && count <= 3;
    });

  // Repair malformed Pixabay keywords before failing the story. This is deliberately
  // limited to the keyword field: story, narration, scenes, originality and safety
  // decisions are not rewritten or bypassed by this recovery path.
  if (!hasValidPixabayKeywordShape_(keywords)) {
    const keywordRepairErrors = [];
    const repairModelOrder = [];
    [successfulModel].concat(models).forEach(name => {
      if (name && repairModelOrder.indexOf(name) === -1) repairModelOrder.push(name);
    });
    let repairedKeywords = null;

    const keywordRepairSchema = {
      type: "OBJECT",
      properties: {
        keywords: { type: "ARRAY", items: { type: "STRING" } }
      },
      required: ["keywords"]
    };

    for (let ri = 0; ri < repairModelOrder.length && !repairedKeywords; ri++) {
      const repairModel = repairModelOrder[ri];
      const repairUrl =
        "https://generativelanguage.googleapis.com/v1beta/models/" +
        encodeURIComponent(repairModel) +
        ":generateContent?key=" +
        encodeURIComponent(apiKey);

      const repairPrompt =
        "Repair ONLY the Pixabay search keywords for this already-approved story. " +
        "Return JSON with exactly one key, keywords, containing exactly THREE distinct, concrete, searchable English phrases. " +
        "Each phrase MUST contain exactly 2 or 3 words and combine the exact animal species with a visible, realistic action from the supplied story. " +
        "Do not use generic terms, emotions, scenery, or broad phrases such as cute animals, happy moment, beautiful nature, animal friendship. " +
        "Examples of valid format: puppy playing; kitten chasing butterfly; rabbit hopping grass. " +
        "Do not change or critique the story. Do not add explanations or markdown.\n\n" +
        "Story topic: " + String(parsed.story_topic || topicOrIdea || "") + "\n" +
        "Title: " + String(parsed.shorts_title || "") + "\n" +
        "Narration: " + script + "\n" +
        "Scene prompts: " + prompts.join(" | ") + "\n" +
        "Previous invalid keywords: " + JSON.stringify(keywords);

      const repairPayload = {
        contents: [{ parts: [{ text: repairPrompt }] }],
        generationConfig: {
          responseMimeType: "application/json",
          responseSchema: keywordRepairSchema,
          temperature: 0.2,
          maxOutputTokens: 512
        }
      };

      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const repairResp = UrlFetchApp.fetch(repairUrl, {
            method: "post",
            contentType: "application/json",
            payload: JSON.stringify(repairPayload),
            muteHttpExceptions: true
          });
          const repairCode = repairResp.getResponseCode();
          const repairBody = repairResp.getContentText();
          if (repairCode !== 200) {
            keywordRepairErrors.push(repairModel + " HTTP " + repairCode + ": " + repairBody.substring(0, 250));
            if (repairCode === 429 || repairCode === 503 || repairCode >= 500) {
              if (attempt === 0) Utilities.sleep(1500);
              else break;
            } else {
              break;
            }
            continue;
          }

          const repairData = JSON.parse(repairBody);
          const repairText = repairData.candidates && repairData.candidates[0] &&
            repairData.candidates[0].content && repairData.candidates[0].content.parts
            ? repairData.candidates[0].content.parts.map(p => p.text || "").join("").replace(/\`\`\`json/gi, "").replace(/\`\`\`/g, "").trim()
            : "";
          const repairJson = repairText ? JSON.parse(repairText) : {};
          const candidateKeywords = Array.isArray(repairJson.keywords)
            ? repairJson.keywords.map(k => String(k || "").trim()).filter(Boolean)
            : [];

          if (hasValidPixabayKeywordShape_(candidateKeywords)) {
            repairedKeywords = candidateKeywords;
            successfulModel = repairModel;
            break;
          }
          keywordRepairErrors.push(repairModel + " returned invalid keyword shape: " + JSON.stringify(candidateKeywords).substring(0, 250));
          break;
        } catch (repairError) {
          keywordRepairErrors.push(repairModel + " repair error: " + String(repairError && repairError.message ? repairError.message : repairError).substring(0, 250));
          break;
        }
      }
    }

    if (repairedKeywords) {
      keywords = repairedKeywords;
      Logger.log("Pixabay keywords automatically repaired using " + successfulModel + ".");
    } else {
      throw new Error(
        "Pixabay keyword gate: automatic repair failed. Gemini must return exactly 3 concrete 2-3 word keywords. " +
        "No generic fallback footage will be used. Repair attempts: " +
        keywordRepairErrors.join(" | ").substring(0, 1000)
      );
    }
  }
  // Repair an out-of-range narration before the final length gate.
  // Only the narration field may change; the approved premise, scenes, originality,
  // safety, animal identities and payoff remain untouched.
  let spokenWordCount = script.split(/\s+/).filter(Boolean).length;
  if (spokenWordCount < 30 || spokenWordCount > 48) {
    const narrationRepairPrompt =
      "Repair ONLY the voiceover_script for this existing Furora Haven story. Return JSON with exactly one key: voiceover_script. " +
      "Write 30-48 spoken English words in natural American English, suitable for a 20-24 second Short; keep spoken narration at or below 21 seconds. " +
      "The current narration has " + spokenWordCount + " words and is outside the required range. " +
      "Preserve the exact story events, animal species and identities, roles, visible actions, sequence, hook, emotional payoff and truthfulness. " +
      "Do not invent events, characters, danger, rescue, dialogue or a new twist. Do not add filler or a slow introduction. " +
      "The first sentence must begin with a concrete visible animal action and must not use an introductory phrase. " +
      "Use concise, natural sentences and make the narration match these existing scenes.\n" +
      "Title: " + String(parsed.shorts_title || "") + "\n" +
      "Story topic: " + String(parsed.story_topic || "") + "\n" +
      "Existing narration: " + script + "\n" +
      "Existing scene prompts: " + prompts.join(" | ") + "\n" +
      "Return only the one-key JSON object.";
    const narrationRepairSchema = {
      type: "OBJECT",
      properties: { voiceover_script: { type: "STRING" } },
      required: ["voiceover_script"]
    };
    const narrationRepairModels = [];
    [successfulModel].concat(models).forEach(name => {
      if (name && narrationRepairModels.indexOf(name) === -1) narrationRepairModels.push(name);
    });
    const narrationRepairErrors = [];
    let narrationRepaired = false;

    for (let ri = 0; ri < narrationRepairModels.length && !narrationRepaired; ri++) {
      const repairModel = narrationRepairModels[ri];
      const repairUrl = "https://generativelanguage.googleapis.com/v1beta/models/" +
        encodeURIComponent(repairModel) + ":generateContent?key=" + encodeURIComponent(apiKey);
      for (let attempt = 0; attempt < 2 && !narrationRepaired; attempt++) {
        try {
          const repairResp = UrlFetchApp.fetch(repairUrl, {
            method: "post",
            contentType: "application/json",
            payload: JSON.stringify({
              contents: [{ parts: [{ text: narrationRepairPrompt }] }],
              generationConfig: {
                responseMimeType: "application/json",
                responseSchema: narrationRepairSchema,
                temperature: 0.2,
                maxOutputTokens: 1024
              }
            }),
            muteHttpExceptions: true
          });
          const repairCode = repairResp.getResponseCode();
          const repairBody = repairResp.getContentText();
          if (repairCode !== 200) {
            narrationRepairErrors.push(repairModel + " HTTP " + repairCode + ": " + repairBody.substring(0, 220));
            if ((repairCode === 408 || repairCode === 429 || repairCode >= 500) && attempt === 0) {
              Utilities.sleep(1500);
              continue;
            }
            break;
          }

          const repairedInfo = parseStoryResponse_(repairBody);
          const repairedScript = String(repairedInfo.parsed.voiceover_script || "").trim();
          const repairedCount = repairedScript.split(/\s+/).filter(Boolean).length;
          if (repairedCount >= 30 && repairedCount <= 48 && !hasWeakOpening(repairedScript)) {
            script = repairedScript;
            parsed.voiceover_script = repairedScript;
            responseInfo = repairedInfo;
            successfulModel = repairModel;
            spokenWordCount = repairedCount;
            narrationRepaired = true;
            break;
          }
          narrationRepairErrors.push(
            repairModel + " returned " + repairedCount +
            " words or a weak opening; required 30-48 words and an action-first hook."
          );
          break;
        } catch (repairError) {
          narrationRepairErrors.push(repairModel + " repair error: " +
            String(repairError && repairError.message ? repairError.message : repairError).substring(0, 220));
          break;
        }
      }
    }

    if (!narrationRepaired) {
      throw new Error(
        "Narration length repair failed safely. Original count: " + spokenWordCount +
        ". Models tried: " + narrationRepairModels.join(", ") +
        ". No story was queued. Details: " + narrationRepairErrors.join(" | ").substring(0, 1200)
      );
    }
  }
  if (spokenWordCount < 30 || spokenWordCount > 48) {
    throw new Error("Narration length gate: expected 30-48 words for a 20-24 second Short; received " + spokenWordCount + ". No story was queued.");
  }
  const characterDialogue = Array.isArray(parsed.character_dialogue)
    ? parsed.character_dialogue.map(x => String(x).trim())
        .filter(x => /^\d{2}:\d{2}\|[^|]{1,30}\|.{1,100}$/.test(x))
        .slice(0, 6).join("\n")
    : "";

  const allowedStyles = ["Heartwarming Bond", "Playful Entertainment", "Curious Surprise", "Emotional Connection"];
  const requestedStyle = String(parsed.creative_style || "Heartwarming Bond").trim();
  const creativeStyle = allowedStyles.indexOf(requestedStyle) >= 0 ? requestedStyle : "Heartwarming Bond";
  return {
    story_topic: String(parsed.story_topic || topicOrIdea || "Furora Haven Story").trim(),
    content_mood: "heartwarming",
    creative_style: creativeStyle,
    shorts_title: String(parsed.shorts_title || topicOrIdea || "Sweet Animal Moment").trim(),
    voiceover_script: script,
    action_prompts: prompts,
    keywords: keywords,
    character_dialogue: characterDialogue,
    ai_disclosure: "AI_ASSISTED_DISCLOSE",
    story_dna: Object.assign(
      parsed.story_dna && typeof parsed.story_dna === "object" ? parsed.story_dna : {
        animal_roles: "", hook_mechanic: "", setting: "", conflict: "", reveal: "", payoff: "", visual_signature: ""
      },
      { creative_style: creativeStyle }
    )
  };
}

/**
 * Conservative pre-publish screening for story text and metadata.
 * This is a risk filter, NOT a platform approval, legal opinion, or video/audio scan.
 */
function runFuroraCompliancePreflight_(story, originalityAudit) {
  const settings = getSettingsMap_();
  const issues = [];
  const title = String(story.shorts_title || "").trim();
  const script = String(story.voiceover_script || "").trim();
  const prompts = Array.isArray(story.action_prompts) ? story.action_prompts.join(" ") : String(story.action_prompts || "");
  // Do not scan visual prompts for banned words: they often contain explicit negative
  // instructions such as "No blood". Screen the actual title/narration instead.
  const spokenText = (title + " " + script).toLowerCase();
  const safetyTerms = [
    /\b(gore|blood|graphic injury|torture|abuse|animal cruelty)\b/i,
    /\b(choke|strangle|poison|set on fire|electrocute)\b/i,
    /\b(jump from|run into traffic|climb power line|eat [a-z ]*chemical)\b/i
  ];
  const safetyHit = safetyTerms.some(re => re.test(spokenText));
  const safety = safetyHit ? "BLOCKED" : "PASS";
  if (safetyHit) issues.push("Potentially unsafe/graphic wording detected; human review and rewrite required.");

  const originality = originalityAudit && originalityAudit.accepted ? "PASS" : "REVIEW";
  if (originality !== "PASS") issues.push("Originality audit did not return an accepted result.");

  const rights = String(settings.asset_rights_confirmation || "NOT_CONFIRMED").toUpperCase();
  const copyright = rights === "CONFIRMED_ORIGINAL_OR_LICENSED" ? "CONFIRMED_BY_OPERATOR" : "REVIEW";
  if (copyright === "REVIEW") issues.push("BGM/SFX/stock asset ownership or licence has not been confirmed in Furora_Settings.");

  const metadataProblems = [];
  if (!title || title.length > 100) metadataProblems.push("title missing or longer than 100 characters");
  if (!script || script.length < 20) metadataProblems.push("voiceover script missing or too short");
  if (!story.ai_disclosure && !story.AI_disclosure) metadataProblems.push("AI disclosure metadata missing");
  const metadata = metadataProblems.length ? "REVIEW" : "PASS";
  if (metadataProblems.length) issues.push("Metadata: " + metadataProblems.join("; "));

  // These are basic content checks only; they do not certify current platform-policy compliance.
  const platformPreflight = (safety === "PASS" && metadata === "PASS")
    ? "BASIC_CHECKS_PASSED_NOT_PLATFORM_APPROVAL"
    : "REVIEW_REQUIRED";

  const blocked = safety === "BLOCKED";
  const pass = safety === "PASS" && originality === "PASS" &&
    copyright === "CONFIRMED_BY_OPERATOR" && metadata === "PASS";
  return {
    status: blocked ? "BLOCKED" : (pass ? "PASS" : "REVIEW"),
    safety: safety,
    originality: originality,
    copyright: copyright,
    metadata: metadata,
    platformPreflight: platformPreflight,
    issues: issues.join(" | ") || "No rule-based text issues detected; final video/audio still requires review.",
    checkedAt: Utilities.formatDate(new Date(), "UTC", "yyyy-MM-dd HH:mm:ss") + " UTC"
  };
}

/** Re-run the text/metadata/rights gate for existing queue rows after settings are updated. */
function recheckAllFuroraComplianceRows() {
  const sheet = getQueueSheet_();
  const map = getQueueHeaderMap_(sheet);
  if (!map["Compliance Status"]) throw new Error("Compliance columns missing. Run setupFuroraSheet() first.");
  let checked = 0;
  for (let rowNum = 2; rowNum <= sheet.getLastRow(); rowNum++) {
    const row = sheet.getRange(rowNum, 1, 1, sheet.getLastColumn()).getValues()[0];
    const story = {
      shorts_title: row[map["Shorts Title"] - 1],
      voiceover_script: row[map["Voiceover Script"] - 1],
      action_prompts: row[map["Action & Visual Prompts"] - 1],
      ai_disclosure: row[map["AI Disclosure"] - 1]
    };
    const originalityAudit = { accepted: String(row[map["Originality Check"] - 1] || "").toUpperCase() === "PASS" };
    const result = runFuroraCompliancePreflight_(story, originalityAudit);
    setQueueCells_(sheet, rowNum, {
      "Compliance Status": result.status,
      "Safety Check": result.safety,
      "Originality Check": result.originality,
      "Copyright Check": result.copyright,
      "Metadata Check": result.metadata,
      "Platform Preflight": result.platformPreflight,
      "Compliance Issues": result.issues,
      "Last Compliance Check (UTC)": result.checkedAt
    });
    checked++;
  }
  Logger.log("Compliance recheck complete. Rows checked: " + checked);
  return checked;
}

/**
 * Every route that dispatches the publishing workflow is guarded here.
 * Only rows about to publish are checked; unrelated historical rows do not block the queue.
 */
function assertFuroraPublishCompliance_() {
  // Compliance is evaluated per selected queue row by publish_furora.py.
  // A historical/unrelated REVIEW row must never block other approved rows.
  const sheet = getQueueSheet_();
  const map = getQueueHeaderMap_(sheet);
  if (!map["Compliance Status"]) {
    throw new Error("Compliance columns missing. Run setupFuroraSheet() before publishing.");
  }
  return true;
}

function enqueueFuroraStory_(topicOrIdea, isAutoIdea) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return { busy: true };
  try {
    return enqueueFuroraStoryCore_(topicOrIdea, isAutoIdea);
  } finally {
    lock.releaseLock();
  }
}

// Core function: caller must already hold the ScriptLock, or use enqueueFuroraStory_ wrapper.
function enqueueFuroraStoryCore_(topicOrIdea, isAutoIdea, replaceRowNum) {
    const sheet = getQueueSheet_();
    const map = getQueueHeaderMap_(sheet);
    const history = getExistingTopicsAndTitles_(sheet, map);

    let story = null;
    let finalAudit = null;
    const maxAttempts = 5;
    for (let tries = 1; tries <= maxAttempts; tries++) {
      const candidate = generateFuroraStory_(topicOrIdea, isAutoIdea, history.list);
      const audit = auditFuroraOriginality_(candidate);
      logFuroraOriginality_(candidate, audit, tries);
      if (audit.accepted) {
        story = candidate;
        finalAudit = audit;
        break;
      }
      history.list.push(candidate.story_topic + " | " + candidate.shorts_title + " | " + candidate.voiceover_script);
    }
    if (!story) {
      throw new Error("Originality Gate: ৫ বার চেষ্টা করেও যথেষ্ট আলাদা গল্প পাওয়া যায়নি। কোনো ভিডিও Queue-তে পাঠানো হয়নি। Furora_Originality_Check দেখুন।");
    }

    const compliance = runFuroraCompliancePreflight_(story, finalAudit);
    const storyId = "FH_" + new Date().getTime();
    const storyTopic = String(story.story_topic || "");
    const storyTitle = String(story.shorts_title || "");
    const storyVoiceover = String(story.voiceover_script || "");
    const storyScenes = JSON.stringify(story.action_prompts || []);
    const storyKeywords = (story.keywords || []).join(", ");
    const storyStyle = String(story.creative_style || "");
    const storyLock = furoraStoryLockHash_([storyId, storyTopic, storyTitle, storyVoiceover, storyScenes, storyKeywords, storyStyle]);
    const record = {
      "Story ID": storyId,
      "Date Added": new Date(),
      "Story Topic": storyTopic,
      "Content Mood": story.content_mood,
      "Shorts Title": storyTitle,
      "Voiceover Script": storyVoiceover,
      "Action & Visual Prompts": storyScenes,
      "Pixabay Keywords": storyKeywords,
      "Character Dialogue": story.character_dialogue || "",
      "AI Disclosure": "AI_ASSISTED_DISCLOSE",
      "Status": "SCRIPT_READY",
      "Video Status": "PENDING",
      "Approval Status": "PENDING",
      "Cleanup Status": "WAITING",
      "Creative Style": storyStyle,
      "Story Lock SHA256": storyLock,
      "Compliance Status": compliance.status,
      "Safety Check": compliance.safety,
      "Originality Check": compliance.originality,
      "Copyright Check": compliance.copyright,
      "Metadata Check": compliance.metadata,
      "Platform Preflight": compliance.platformPreflight,
      "Compliance Issues": compliance.issues
    };
    let rowNum;
    let retryBackup = null;
    let retryHeaders = null;
    if (replaceRowNum !== undefined && replaceRowNum !== null && replaceRowNum !== "") {
      rowNum = Number(replaceRowNum);
      const statusCol = map["Status"];
      if (!Number.isInteger(rowNum) || rowNum < 2 || rowNum > sheet.getLastRow() || !statusCol ||
          String(sheet.getRange(rowNum, statusCol).getValue()).trim().toUpperCase() !== "ERROR") {
        throw new Error("Retry overwrite blocked: target Queue row is invalid or no longer ERROR.");
      }
      retryHeaders = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0].map(h => String(h).trim());
      retryBackup = sheet.getRange(rowNum, 1, 1, retryHeaders.length).getValues()[0];
      const values = retryHeaders.map(header => Object.prototype.hasOwnProperty.call(record, header) ? record[header] : "");
      try {
        sheet.getRange(rowNum, 1, 1, retryHeaders.length).setValues([values]);
        saveFuroraStoryHistory_(rowNum, story, finalAudit);
      } catch (writeErr) {
        // Keep the final Queue clean: if history persistence fails, restore the
        // exact failed row rather than leaving a half-committed replacement.
        try {
          sheet.getRange(rowNum, 1, 1, retryHeaders.length).setValues([retryBackup]);
          SpreadsheetApp.flush();
        } catch (rollbackErr) {
          throw new Error("Retry save failed and automatic rollback also failed. Original error: " +
            String(writeErr.message || writeErr) + "; rollback error: " +
            String(rollbackErr.message || rollbackErr));
        }
        throw new Error("Retry save failed; the original Queue row was restored. " +
          String(writeErr.message || writeErr));
      }
    } else {
      rowNum = appendStoryRow_(sheet, record);
      saveFuroraStoryHistory_(rowNum, story, finalAudit);
    }

    let dispatched = false;
    let dispatchErr = "";
    try {
      dispatched = triggerFuroraWorkflow_(FURORA_CONFIG.GITHUB_GENERATE_WORKFLOW, { row_number: String(rowNum) });
      if (dispatched) markScheduledWorkflowDispatch_("generate");
    } catch (e) {
      dispatchErr = String(e.message).substring(0, 400);
      setQueueCells_(sheet, rowNum, { "Last Error": dispatchErr });
      sendFuroraErrorAlert_("GitHub video-generation workflow dispatch", e, "Queue row " + rowNum);
    }

    return {
      busy: false,
      rowNum: rowNum,
      title: story.shorts_title,
      mood: story.content_mood,
      creativeStyle: story.creative_style,
      dispatched: dispatched,
      dispatchErr: dispatchErr,
      originalityScore: finalAudit ? finalAudit.similarityPercent : null,
      originalityStatus: finalAudit ? finalAudit.status : "NOT_CHECKED"
    };
}

// ============================================================
// FURORA HAVEN ORIGINALITY ENGINE (lexical + independent Gemini audit)
// Scores are screening heuristics, not proof of legal or absolute uniqueness.
// ============================================================
function ensureFuroraOriginalitySheets_(ss, skipQueueBackfill) {
  const specs = [
    [FURORA_CONFIG.STORY_HISTORY_SHEET, ["Story ID", "Queue Row", "Created At UTC", "Topic", "Title", "Voiceover", "Scene Prompts", "Animal Roles", "Hook Mechanic", "Setting", "Conflict", "Reveal", "Payoff", "Visual Signature", "Originality Score", "Audit Status", "Creative Style"]],
    [FURORA_CONFIG.ORIGINALITY_SHEET, ["Checked At UTC", "Topic", "Title", "Lexical Similarity %", "AI Similarity %", "Final Similarity %", "Decision", "Compared Story", "Reason", "Attempt"]]
  ];
  specs.forEach(spec => {
    let sh = ss.getSheetByName(spec[0]);
    if (!sh) sh = ss.insertSheet(spec[0]);
    ensureFuroraHeaders_(sh, spec[1], "#5e35b1");
  });
  if (!skipQueueBackfill) backfillFuroraStoryHistoryFromQueue_();
}

function backfillFuroraStoryHistoryFromQueue_() {
  const ss = getFuroraSpreadsheet_();
  const queue = ss.getSheetByName(FURORA_CONFIG.QUEUE_SHEET);
  const history = ss.getSheetByName(FURORA_CONFIG.STORY_HISTORY_SHEET);
  if (!queue || !history || queue.getLastRow() < 2) return;
  const historyMap = getFuroraHeaderMap_(history);
  const queueMap = getQueueHeaderMap_(queue);
  const requiredQueue = ["Story ID", "Story Topic", "Shorts Title", "Voiceover Script", "Action & Visual Prompts"];
  const missingQueue = requiredQueue.filter(h => !queueMap[h]);
  if (missingQueue.length) throw new Error("Story History backfill বন্ধ: Queue-তে প্রয়োজনীয় header নেই: " + missingQueue.join(", "));
  const requiredHistory = ["Story ID", "Queue Row", "Created At UTC", "Topic", "Title", "Voiceover", "Scene Prompts", "Originality Score", "Audit Status"];
  const missingHistory = requiredHistory.filter(h => !historyMap[h]);
  if (missingHistory.length) throw new Error("Story History backfill বন্ধ: History-তে প্রয়োজনীয় header নেই: " + missingHistory.join(", "));
  const existing = {};
  if (history.getLastRow() > 1) {
    history.getRange(2, historyMap["Story ID"], history.getLastRow() - 1, 1).getValues()
      .forEach(r => { if (r[0]) existing[String(r[0])] = true; });
  }
  const rows = queue.getRange(2, 1, queue.getLastRow() - 1, queue.getLastColumn()).getValues();
  rows.forEach((r, i) => {
    const id = String(r[queueMap["Story ID"] - 1] || "");
    if (!id || existing[id]) return;
    const topic = String(r[queueMap["Story Topic"] - 1] || "");
    const title = String(r[queueMap["Shorts Title"] - 1] || "");
    const voice = String(r[queueMap["Voiceover Script"] - 1] || "");
    const scenes = String(r[queueMap["Action & Visual Prompts"] - 1] || "");
    if (!topic && !title && !voice && !scenes) return;
    appendFuroraMappedRow_(history, {
      "Story ID": id, "Queue Row": i + 2, "Created At UTC": new Date(),
      "Topic": topic, "Title": title, "Voiceover": voice, "Scene Prompts": scenes,
      "Originality Score": 0, "Audit Status": "LEGACY_IMPORTED_DNA_LIMITED"
    });
    existing[id] = true;
  });
}

function furoraTokens_(value) {
  const stop = {the:1,and:1,with:1,from:1,that:1,this:1,then:1,when:1,into:1,while:1,after:1,before:1,they:1,their:1,was:1,were:1,for:1,are:1,his:1,her:1,its:1,who:1,what:1,how:1};
  return String(value || "").toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter(t => t.length > 2 && !stop[t]);
}

function furoraJaccard_(a, b) {
  const A = {}; furoraTokens_(a).forEach(t => A[t] = true);
  const B = {}; furoraTokens_(b).forEach(t => B[t] = true);
  const ak = Object.keys(A), bk = Object.keys(B);
  if (!ak.length || !bk.length) return 0;
  let intersection = 0; ak.forEach(t => { if (B[t]) intersection++; });
  return intersection / (ak.length + bk.length - intersection);
}

function getFuroraStoryHistoryForAudit_() {
  const ss = getFuroraSpreadsheet_();
  const archiveById = {};

  // Read the complete Story History archive, not only the latest 200 entries.
  const history = ss.getSheetByName(FURORA_CONFIG.STORY_HISTORY_SHEET);
  if (history && history.getLastRow() > 1) {
    const headers = history.getRange(1, 1, 1, history.getLastColumn()).getValues()[0].map(String);
    const hm = {};
    headers.forEach((h, i) => { hm[String(h).trim()] = i; });
    const values = history.getRange(2, 1, history.getLastRow() - 1, history.getLastColumn()).getValues();
    values.forEach((r, i) => {
      const id = String(r[hm["Story ID"]] || "HISTORY_ROW_" + (i + 2));
      archiveById[id] = {
        id: id,
        topic: String(r[hm["Topic"]] || ""),
        title: String(r[hm["Title"]] || ""),
        voiceover: String(r[hm["Voiceover"]] || "").slice(0, 1200),
        scenes: String(r[hm["Scene Prompts"]] || "").slice(0, 1200),
        dna: [
          r[hm["Animal Roles"]], r[hm["Hook Mechanic"]], r[hm["Setting"]],
          r[hm["Conflict"]], r[hm["Reveal"]], r[hm["Payoff"]],
          r[hm["Visual Signature"]], r[hm["Creative Style"]]
        ].map(v => String(v || "")).join(" | ")
      };
    });
  }

  // Also read every Queue row. This includes legacy stories and rows that
  // may not yet have been copied into the Story History ledger.
  const queue = ss.getSheetByName(FURORA_CONFIG.QUEUE_SHEET);
  if (queue && queue.getLastRow() > 1) {
    const qm = getQueueHeaderMap_(queue);
    const values = queue.getRange(2, 1, queue.getLastRow() - 1, queue.getLastColumn()).getValues();
    values.forEach((r, i) => {
      const id = String(r[(qm["Story ID"] || 1) - 1] || "QUEUE_ROW_" + (i + 2));
      const existing = archiveById[id] || {};
      archiveById[id] = {
        id: id,
        topic: existing.topic || String(r[(qm["Story Topic"] || 0) - 1] || ""),
        title: existing.title || String(r[(qm["Shorts Title"] || 0) - 1] || ""),
        voiceover: existing.voiceover || String(r[(qm["Voiceover Script"] || 0) - 1] || "").slice(0, 1200),
        scenes: existing.scenes || String(r[(qm["Action & Visual Prompts"] || 0) - 1] || "").slice(0, 1200),
        dna: existing.dna || String(r[(qm["Creative Style"] || 0) - 1] || "")
      };
    });
  }

  return Object.keys(archiveById).map(id => archiveById[id])
    .filter(x => x.topic || x.title || x.voiceover || x.scenes);
}

function auditFuroraOriginality_(story) {
  const hist = getFuroraStoryHistoryForAudit_();
  const dna = story.story_dna || {};
  const candidateText = [story.story_topic, story.shorts_title, story.voiceover_script,
    (story.action_prompts || []).join(" "), Object.keys(dna).map(k => dna[k]).join(" ")].join(" ");

  // Rank archive entries by lexical overlap, then ask Gemini to compare only the closest candidates.
  // This avoids asking the model to summarize a large archive and over-penalize generic animal/kindness themes.
  const ranked = hist.map(h => {
    const compare = [h.topic,h.title,h.voiceover,h.scenes,h.dna].join(" ");
    return { story: h, score: furoraJaccard_(candidateText, compare) };
  }).sort((a,b) => b.score-a.score).slice(0,8);
  const lexicalMax = ranked.length ? ranked[0].score : 0;
  const closest = ranked.length ? (ranked[0].story.title || ranked[0].story.id) : "NONE";
  let aiScore = 0, aiReason = "No prior story archive; lexical screening only.", aiClosest = closest;

  if (ranked.length) {
    const compact = ranked.map(x => ({
      id:x.story.id, title:x.story.title, topic:x.story.topic,
      voiceover:x.story.voiceover, story_dna:x.story.dna,
      lexical_overlap_percent:Math.round(x.score*100)
    }));
    const prompt = "You are a strict but fair story-originality auditor. Compare the candidate ONLY with the supplied closest archive entries. Do not call stories duplicates merely because they feature animals, friendship, kindness, curiosity, a forest/coast, or a happy ending. Those are broad genre elements. A high similarity score is justified only when the central premise/action mechanic and the sequence of events are substantially the same. Different species or props alone do not make a repeated premise original. Evaluate: (a) central action/premise, (b) animal roles, (c) hook mechanic, (d) obstacle/conflict, (e) reveal, (f) visual sequence, (g) payoff, and (h) title wording/title structure. Repeated title frames such as 'The Backyard ...' or 'The Little ...' should be flagged as title-pattern repetition, but a similar title alone must not make a genuinely different plot a duplicate. Return 0-100 similarity for the SINGLE closest match. Use 0-20 for clearly different plots sharing only genre or mood; 21-35 for some structural resemblance but materially different action; 36-60 for several matching structural elements; 61-100 only for essentially the same plot with superficial substitutions. If archive entry has missing/legacy DNA, do not assume it matches. Explain which concrete event sequence matches. Return ONLY JSON: {\"similarity_percent\":0,\"closest_story\":\"title or NONE\",\"same_core_premise\":false,\"matching_dimensions\":[],\"reason\":\"brief concrete explanation\"}.\nCANDIDATE:\n" + JSON.stringify({topic:story.story_topic,title:story.shorts_title,voiceover:story.voiceover_script,scenes:story.action_prompts,dna:dna}) + "\nCLOSEST ARCHIVE STORIES:\n" + JSON.stringify(compact);
    const apiKey = getFuroraProp_("GEMINI_API_KEY");
    const models = [FURORA_CONFIG.GEMINI_MODEL].concat(FURORA_CONFIG.GEMINI_FALLBACK_MODELS || []).filter(Boolean);
    let parsed = null, errors = [], successfulModel = "";
    const retryableHttp = [408, 429, 500, 502, 503, 504];
    const retryWaitMs = [1200, 2500];
    for (let i = 0; i < models.length && !parsed; i++) {
      const modelName = models[i];
      const url = "https://generativelanguage.googleapis.com/v1beta/models/" + encodeURIComponent(modelName) + ":generateContent?key=" + encodeURIComponent(apiKey);
      for (let attempt = 0; attempt < 3 && !parsed; attempt++) {
        try {
          const resp = UrlFetchApp.fetch(url, {
            method: "post", contentType: "application/json",
            payload: JSON.stringify({contents:[{parts:[{text:prompt}]}],generationConfig:{responseMimeType:"application/json",temperature:0.1,maxOutputTokens:2048}}),
            muteHttpExceptions: true
          });
          const code = resp.getResponseCode(), body = resp.getContentText() || "";
          if (code === 200) {
            const d = JSON.parse(body);
            const candidate = d.candidates && d.candidates[0] ? d.candidates[0] : {};
            const parts = candidate.content && Array.isArray(candidate.content.parts) ? candidate.content.parts : [];
            const t = parts.filter(x => x.text && !x.thought).map(x => x.text).join("")
              .replace(/```json/gi, "").replace(/```/g, "").trim();
            const candidateJson = JSON.parse(t);
            if (!candidateJson || typeof candidateJson !== "object" ||
                !Number.isFinite(Number(candidateJson.similarity_percent))) {
              throw new Error("Audit JSON missing numeric similarity_percent; finishReason=" +
                String(candidate.finishReason || "UNKNOWN") + "; preview=" + t.substring(0, 250));
            }
            parsed = candidateJson; successfulModel = modelName; break;
          }
          errors.push(modelName + " attempt " + (attempt + 1) + ": HTTP " + code + " " + body.substring(0, 220));
          if (!retryableHttp.includes(code)) break;
        } catch (e) {
          errors.push(modelName + " attempt " + (attempt + 1) + ": " + String(e && e.message ? e.message : e).substring(0, 260));
        }
        if (attempt < 2) Utilities.sleep(retryWaitMs[attempt]);
      }
    }
    if (!parsed) {
      throw new Error("Originality semantic audit unavailable after retrying " + models.length +
        " Gemini models; fail-closed. " + errors.join(" || ").substring(0, 1800));
    }
    aiScore = Math.max(0,Math.min(100,Number(parsed.similarity_percent)||0));
    aiReason = "[" + successfulModel + "] " + String(parsed.reason||"").slice(0,450);
    aiClosest = String(parsed.closest_story||closest).slice(0,200);
    const dimensions = Array.isArray(parsed.matching_dimensions) ? parsed.matching_dimensions : [];
    // If the model reports no shared core premise and fewer than 3 concrete dimensions, cap its score.
    if (parsed.same_core_premise === false && dimensions.length < 3) aiScore = Math.min(aiScore,35);
  }

  const lexicalPercent = Math.round(lexicalMax*100);
  const finalPercent = Math.max(lexicalPercent, aiScore);
  // 35 is a screening threshold, not a guarantee of legal or absolute uniqueness.
  const accepted = finalPercent <= 35;
  return {accepted:accepted, status:accepted?"PASS":"REWRITE_REQUIRED", lexicalPercent:lexicalPercent, aiPercent:Math.round(aiScore), similarityPercent:Math.round(finalPercent), closestStory:aiClosest, reason:aiReason};
}

function logFuroraOriginality_(story, audit, attempt) {
  const sh = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.ORIGINALITY_SHEET);
  sh.appendRow([new Date(),story.story_topic,story.shorts_title,audit.lexicalPercent,audit.aiPercent,audit.similarityPercent,audit.status,audit.closestStory,audit.reason,attempt]);
}

function saveFuroraStoryHistory_(queueRow, story, audit) {
  const sh = getFuroraSpreadsheet_().getSheetByName(FURORA_CONFIG.STORY_HISTORY_SHEET);
  const d = story.story_dna || {};
  const queue = getQueueSheet_();
  const id = String(queue.getRange(queueRow,1).getValue() || ("FH_"+new Date().getTime()));
  sh.appendRow([id,queueRow,new Date(),story.story_topic,story.shorts_title,story.voiceover_script,
    JSON.stringify(story.action_prompts),d.animal_roles||"",d.hook_mechanic||"",d.setting||"",d.conflict||"",d.reveal||"",d.payoff||"",d.visual_signature||"",audit.similarityPercent,audit.status,story.creative_style||"Heartwarming Bond"]);
}

function runFuroraOriginalitySelfTest() {
  const a = "A tiny otter rings a brass bell to call a sleepy dog, who follows it to a hidden pond.";
  const b = "A small otter rings a brass bell to wake a dog, then leads it toward a secret pond.";
  const c = "A curious rabbit rolls a blue ball down a hill while two ducklings chase it.";
  const d = "A fox pup places a shiny acorn beside a sleeping badger kit in a sunny forest hollow.";
  const e = "A young otter discovers a floating ring, dives beneath a log, and nudges it through a narrow gap to reach its family.";
  const near = furoraJaccard_(a,b), far = furoraJaccard_(a,c), treasureNear = furoraJaccard_(d, "A raccoon brings a bright leaf to a resting turtle in a sunny woodland clearing."), actionFar = furoraJaccard_(d,e);
  if (!(near > far)) throw new Error("Originality lexical self-test failed");
  if (!(treasureNear > actionFar)) throw new Error("Originality treasure-template self-test failed");
  Logger.log("Originality lexical self-test passed. Similarity near="+near+", far="+far+", repeated-template="+treasureNear+", distinct-action="+actionFar);
}

function triggerFuroraWorkflow_(workflowFile, inputsObj) {
  if (String(workflowFile || "").toLowerCase() === String(FURORA_CONFIG.GITHUB_PUBLISH_WORKFLOW).toLowerCase()) {
    assertFuroraPublishCompliance_();
  }
  const token = getFuroraProp_("GITHUB_TOKEN");
  const url =
    "https://api.github.com/repos/" +
    FURORA_CONFIG.GITHUB_REPO +
    "/actions/workflows/" +
    workflowFile +
    "/dispatches";

  const body = { ref: FURORA_CONFIG.GITHUB_BRANCH };
  if (inputsObj && Object.keys(inputsObj).length > 0) {
    body.inputs = inputsObj;
  }

  const resp = UrlFetchApp.fetch(url, {
    method: "post",
    headers: {
      Authorization: "Bearer " + token,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28"
    },
    contentType: "application/json",
    payload: JSON.stringify(body),
    muteHttpExceptions: true
  });

  if (resp.getResponseCode() !== 204) {
    throw new Error("GitHub Dispatch (" + workflowFile + ") HTTP " + resp.getResponseCode() + ": " + resp.getContentText().substring(0, 400));
  }
  return true;
}

function doGet(e) {
  return ContentService.createTextOutput("Furora Haven Bot OK");
}

function doPost(e) {
  try {
    if (!e || !e.postData || !e.postData.contents) return ContentService.createTextOutput("Empty");
    const update = JSON.parse(e.postData.contents);

    if (update.update_id !== undefined) {
      const cache = CacheService.getScriptCache();
      const k = "fh_upd_" + update.update_id;
      if (cache.get(k)) return ContentService.createTextOutput("Dup");
      cache.put(k, "1", FURORA_CONFIG.UPDATE_CACHE_SECONDS);
    }

    if (update.message && (update.message.text || update.message.video || update.message.document)) {
      handleFuroraMessage_(update.message);
    }
    if (update.callback_query) {
      handleFuroraCallback_(update.callback_query);
    }
  } catch (err) {
    console.error(err.stack);
    sendFuroraErrorAlert_("Telegram webhook handler", err);
  }
  return ContentService.createTextOutput("OK");
}

function getFuroraClipQueueSheet_() {
  // Persisted spreadsheet ID supports time-driven triggers without an active UI.
  const ss = getFuroraSpreadsheet_();
  if (!ss) throw new Error("Google Spreadsheet পাওয়া যায়নি; Clip Queue তৈরি করা যায়নি।");
  let sheet = ss.getSheetByName("Furora_Clip_Queue");
  if (!sheet) sheet = ss.insertSheet("Furora_Clip_Queue");
  ensureFuroraHeaders_(sheet, [
    "Batch ID", "Telegram File Unique ID", "Telegram File ID", "Telegram Message ID",
    "Received At (UTC)", "Status", "Last Error", "File Name", "MIME Type",
    "File Size (Bytes)", "Duration (Seconds)", "Workflow Run ID",
    "Preview Telegram File ID", "Approval Status", "Approved At (UTC)",
    "Publish Status", "Published At (UTC)", "Preview Artifact Name", "Preview Workflow Run URL"
  ], "#0b8043");
  return sheet;
}

function handleFuroraClipMessage_(message) {
  const chatId = String(message && message.chat && message.chat.id || "");
  if (chatId !== getFuroraProp_("TELEGRAM_CHAT_ID")) return false;
  const video = message.video || (message.document && /^video\//i.test(String(message.document.mime_type || "")) ? message.document : null);
  if (!video) return false;
  const fileId = String(video.file_id || "");
  const uniqueId = String(video.file_unique_id || "");
  const fileSize = Number(video.file_size || 0);
  if (!fileId || !uniqueId) throw new Error("Telegram file_id/file_unique_id missing; duplicate-safe intake cannot continue.");
  if (fileSize > 20 * 1024 * 1024) {
    sendFuroraMsg_(chatId, "⚠️ ক্লিপটি ২০ MB-এর বেশি। কমপ্রেস করে আবার পাঠান।");
    return true;
  }

  const group = String(message.media_group_id || "");
  const batchId = group ? "album_" + group : "single_" + String(message.message_id);
  const props = PropertiesService.getScriptProperties();
  const key = "FH_CLIP_BATCH_" + batchId;
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) throw new Error("Clip intake is busy; Telegram update will retry safely.");
  try {
    const sheet = getFuroraClipQueueSheet_();
    const columns = getFuroraHeaderMap_(sheet);
    const last = sheet.getLastRow();
    if (last > 1 && columns["Telegram File Unique ID"]) {
      const ids = sheet.getRange(2, columns["Telegram File Unique ID"], last - 1, 1).getValues().flat().map(String);
      if (ids.indexOf(uniqueId) !== -1) {
        sendFuroraMsg_(chatId, "⏭️ এই ভিডিওটি আগে Clip Mode-এ গ্রহণ করা হয়েছে। ডুপ্লিকেট হিসেবে বাদ দেওয়া হয়েছে।");
        return true;
      }
    }

    let batch = {};
    try { batch = JSON.parse(props.getProperty(key) || "{}"); } catch (e) {}
    batch.chat_id = chatId;
    batch.updated_at = Date.now();
    batch.files = Array.isArray(batch.files) ? batch.files : [];
    if (batch.files.length >= 5) {
      sendFuroraMsg_(chatId, "একটি ব্যাচে সর্বোচ্চ ৫টি ভিডিও নেওয়া হবে।");
      return true;
    }
    const duration = Number(video.duration || 0);
    const mimeType = String(video.mime_type || (message.video ? "video/mp4" : (message.document && message.document.mime_type) || ""));
    const fileName = String(video.file_name || (message.document && message.document.file_name) || "");
    batch.files.push({ file_id: fileId, file_unique_id: uniqueId, duration: duration, file_size: fileSize });
    const queueRow = appendFuroraMappedRow_(sheet, {
      "Batch ID": batchId,
      "Telegram File Unique ID": uniqueId,
      "Telegram File ID": fileId,
      "Telegram Message ID": String(message.message_id || ""),
      "Received At (UTC)": new Date().toISOString(),
      "Status": "RECEIVED",
      "Last Error": "",
      "File Name": fileName,
      "MIME Type": mimeType,
      "File Size (Bytes)": fileSize,
      "Duration (Seconds)": duration,
      "Approval Status": "PENDING",
      "Publish Status": "NOT_QUEUED"
    });
    if (!batch.queue_row) batch.queue_row = queueRow;
    props.setProperty(key, JSON.stringify(batch));
    sendFuroraMsg_(chatId, "🎬 Clip Mode-এ " + batch.files.length + "/5টি নতুন ক্লিপ গ্রহণ করা হয়েছে। ৯০ সেকেন্ড পর এডিটিং শুরু হবে।");
    return true;
  } finally {
    lock.releaseLock();
  }
}

function dispatchPendingFuroraClipBatches_() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try {
    const props = PropertiesService.getScriptProperties();
    const all = props.getProperties();
    Object.keys(all).forEach(key => {
      if (key.indexOf("FH_CLIP_BATCH_") !== 0) return;
      let batch;
      try { batch = JSON.parse(all[key]); } catch (e) {
        const badBatchId = key.substring(14);
        props.deleteProperty(key);
        sendFuroraErrorAlert_("Clip Mode invalid batch data", e, badBatchId);
        return;
      }
      if (!batch || !Array.isArray(batch.files) || !batch.files.length ||
          Date.now() - Number(batch.updated_at || 0) < 90000) return;
      const batchId = key.substring(14);
      const dispatchKey = "FH_CLIP_DISPATCHED_" + batchId;
      if (props.getProperty(dispatchKey) === "1") return;
      try {
        triggerFuroraWorkflow_("clip_mode.yml", {
          batch_id: batchId,
          files_json: JSON.stringify(batch.files),
          queue_row: String(batch.queue_row || "")
        });
        // Record the successful dispatch before any non-critical sheet/Telegram updates.
        props.setProperty(dispatchKey, "1");
        props.deleteProperty(key);
        const sheet = getFuroraClipQueueSheet_();
        const values = sheet.getDataRange().getValues();
        const columns = getFuroraHeaderMap_(sheet);
        const batchColumn = columns["Batch ID"] || 1;
        for (let i = 1; i < values.length; i++) {
          if (String(values[i][batchColumn - 1]) === batchId) {
            if (columns["Status"]) sheet.getRange(i + 1, columns["Status"]).setValue("PROCESSING");
            if (columns["Last Error"]) sheet.getRange(i + 1, columns["Last Error"]).clearContent();
          }
        }
        sendFuroraMsg_(batch.chat_id, "🚀 Clip Mode workflow শুরু হয়েছে।");
      } catch (e) {
        try {
          const sheet = getFuroraClipQueueSheet_();
          const values = sheet.getDataRange().getValues();
          const detail = String(e && e.message ? e.message : e).substring(0, 450);
          for (let i = 1; i < values.length; i++) {
            const columns = getFuroraHeaderMap_(sheet);
            if (String(values[i][(columns["Batch ID"] || 1) - 1]) === batchId && columns["Last Error"]) {
              sheet.getRange(i + 1, columns["Last Error"]).setValue(detail);
              if (columns["Status"]) sheet.getRange(i + 1, columns["Status"]).setValue("DISPATCH_ERROR");
            }
          }
        } catch (sheetErr) {
          console.error("Clip Queue error logging failed: " + String(sheetErr && sheetErr.message ? sheetErr.message : sheetErr));
        }
        sendFuroraErrorAlert_("Clip Mode dispatch", e, key);
      }
    });
  } finally {
    lock.releaseLock();
  }
}

function handleFuroraMessage_(message) {
  if (handleFuroraClipMessage_(message)) return;
  const chatId = String(message.chat.id);
  if (chatId !== getFuroraProp_("TELEGRAM_CHAT_ID")) return;

  const text = String(message.text || "").trim();
  const cache = CacheService.getScriptCache();

  const pendingRow = cache.get("fh_sched_row_" + chatId);
  if (pendingRow && !text.startsWith("/")) {
    if (applyScheduleToRow_(chatId, Number(pendingRow), text)) {
      cache.remove("fh_sched_row_" + chatId);
    }
    return;
  }

  if (/^\/(?:help|start)(?:@\w+)?$/i.test(text)) {
    sendFuroraMsg_(
      chatId,
      "🐾 <b>Furora Haven Autonomous & Control Bot</b>\n\n" +
      "• <code>/idea</code> — এখনই চ্যানেল অ্যানালাইজ করে নতুন ইউনিক ভিডিও তৈরি করবে\n" +
      "• <code>/make গল্প বা টপিক</code> — নির্দিষ্ট টপিক দিয়ে ভিডিও তৈরি করবে\n" +
      "• <code>/automode on</code> বা <code>/automode off</code> — অটো-জেনারেশন ও অটো-পাবলিশ চালু/বন্ধ করবে\n" +
      "• <code>/limit</code> — বর্তমান দৈনিক পাবলিশ লিমিট দেখাবে\n" +
      "• <code>/setlimit 2</code> বা <code>/setlimit 3</code> — দৈনিক লিমিট লক/পরিবর্তন করবে (সর্বোচ্চ ৩)\n" +
      "• <code>/status</code> — কিউ ও আজকের পাবলিশ সংখ্যা দেখাবে\n" +
      "• <code>/channels</code> — ৪টি চ্যানেলের লিংক ও অ্যানালিটিক্স সারসংক্ষেপ দেখাবে\n" +
      "• <code>/engage</code> — কমেন্ট চেক, অটো-রিপ্লাই ও চ্যানেল রিসার্চ চালাবে\n" +
      "• <code>/publish</code> — লিমিট ও শিডিউল অনুযায়ী পাবলিশ ওয়ার্কফ্লো চালাবে\n" +
      "• <code>/forcepublish Row</code> — দৈনিক লিমিট ওভাররাইড করে ম্যানুয়ালি পাবলিশ করবে\n" +
      "• <code>/schedule Row সময়</code> — নির্দিষ্ট সময়ে পাবলিশ শিডিউল করবে"
    );
    return;
  }

  const autoMatch = text.match(/^\/automode(?:@\w+)?\s+(on|off)$/i);
  if (autoMatch) {
    const mode = autoMatch[1].toUpperCase();
    updateSetting_("auto_generate_daily", mode);
    updateSetting_("auto_publish_mode", mode);
    sendFuroraMsg_(
      chatId,
      mode === "ON"
        ? "✅ <b>Autonomous Mode ON:</b> সিস্টেম প্রতিদিন চ্যানেল অ্যানালাইজ করে নিজে থেকেই ইউনিক ভিডিও তৈরি করবে এবং দৈনিক লিমিট অনুযায়ী অটো-পাবলিশ করবে।"
        : "⏸️ <b>Autonomous Mode OFF:</b> অটো-জেনারেশন ও অটো-পাবলিশ বন্ধ করা হয়েছে। এখন বট দিয়ে ম্যানুয়ালি কন্ট্রোল করবেন।"
    );
    return;
  }

  if (/^\/limit(?:@\w+)?$/i.test(text)) {
    const s = getSettingsMap_();
    const sheet = getQueueSheet_();
    const map = getQueueHeaderMap_(sheet);
    const usedToday = getPublishedTodayCount_(sheet, map);
    sendFuroraMsg_(
      chatId,
      "🔒 <b>দৈনিক পাবলিশ লিমিট ও অটো-মোড:</b>\n\n" +
      "• দৈনিক লিমিট: <b>" + s.daily_publish_limit + "</b> ভিডিও/দিন (হার্ড ক্যাপ: " + s.max_daily_cap + ")\n" +
      "• আজ পাবলিশ হয়েছে: <b>" + usedToday + "</b> টি\n" +
      "• অটো ভিডিও তৈরি: <b>" + s.auto_generate_daily + "</b> | অটো পাবলিশ: <b>" + s.auto_publish_mode + "</b>\n" +
      "• প্ল্যাটফর্ম গ্যাপ: <b>" + s.stagger_minutes + " মিনিট</b>\n\n" +
      "পরিবর্তন করতে: <code>/setlimit 2</code> বা <code>/setlimit 3</code>"
    );
    return;
  }

  const limMatch = text.match(/^\/setlimit(?:@\w+)?\s+(\d+)$/i);
  if (limMatch) {
    const requested = Number(limMatch[1]);
    const cap = Number(getSettingsMap_().max_daily_cap || FURORA_CONFIG.MAX_DAILY_CAP);
    if (requested < 1 || requested > cap) {
      sendFuroraMsg_(chatId, "⚠️ লিমিট <b>1</b> থেকে <b>" + cap + "</b>-এর মধ্যে হতে হবে।");
      return;
    }
    updateSetting_("daily_publish_limit", requested);
    sendFuroraMsg_(chatId, "✅ দৈনিক পাবলিশ লিমিট <b>" + requested + "</b>-এ লক করা হয়েছে।");
    return;
  }

  if (/^\/status(?:@\w+)?$/i.test(text)) {
    const sheet = getQueueSheet_();
    const map = getQueueHeaderMap_(sheet);
    const s = getSettingsMap_();
    const usedToday = getPublishedTodayCount_(sheet, map);
    const rows = sheet.getLastRow() > 1 ? sheet.getRange(2, 1, sheet.getLastRow() - 1, sheet.getLastColumn()).getValues() : [];

    const counts = { SCRIPT_READY: 0, PENDING_APPROVAL: 0, APPROVED: 0, SCHEDULED: 0, PUBLISHED: 0, ERROR: 0 };
    rows.forEach(r => {
      const st = String(r[map["Status"] - 1] || "").trim();
      if (counts[st] !== undefined) counts[st]++;
      else if (st.includes("ERROR")) counts.ERROR++;
    });

    sendFuroraMsg_(
      chatId,
      "📊 <b>Furora Haven Queue Status</b>\n\n" +
      "• Today Published: <b>" + usedToday + " / " + s.daily_publish_limit + "</b>\n" +
      "• Auto-Generate: <b>" + s.auto_generate_daily + "</b> | Auto-Publish: <b>" + s.auto_publish_mode + "</b>\n" +
      "• Script Ready: <b>" + counts.SCRIPT_READY + "</b>\n" +
      "• Pending Approval: <b>" + counts.PENDING_APPROVAL + "</b>\n" +
      "• Approved (Queued): <b>" + counts.APPROVED + "</b>\n" +
      "• Scheduled: <b>" + counts.SCHEDULED + "</b>\n" +
      "• Total Published: <b>" + counts.PUBLISHED + "</b>\n" +
      "• Errors: <b>" + counts.ERROR + "</b>"
    );
    return;
  }

  if (/^\/channels(?:@\w+)?$/i.test(text)) {
    const ctx = buildResearchContext_();
    sendFuroraMsg_(
      chatId,
      "🌐 <b>Furora Haven Channels (United States-focused)</b>\n\n" +
      "• YouTube: " + FURORA_CONFIG.CHANNELS.youtube + "\n" +
      "• Facebook: " + FURORA_CONFIG.CHANNELS.facebook + "\n" +
      "• Instagram: " + FURORA_CONFIG.CHANNELS.instagram + "\n" +
      "• TikTok: " + FURORA_CONFIG.CHANNELS.tiktok + "\n\n" +
      "📈 <b>Research & Peak Insights:</b>\n" + escHtml_(ctx.recentInsights)
    );
    return;
  }

  if (/^\/engage(?:@\w+)?$/i.test(text)) {
    try {
      triggerFuroraWorkflow_(FURORA_CONFIG.GITHUB_ENGAGE_WORKFLOW);
      sendFuroraMsg_(chatId, "💬 <b>Analytics & Auto-Comment Workflow</b> চালু করা হয়েছে।");
    } catch (e) {
      sendFuroraMsg_(chatId, "❌ Engage trigger error: <code>" + escHtml_(e.message) + "</code>");
    }
    return;
  }

  if (/^\/publish(?:@\w+)?$/i.test(text)) {
    try {
      triggerFuroraWorkflow_(FURORA_CONFIG.GITHUB_PUBLISH_WORKFLOW);
      sendFuroraMsg_(chatId, "🚀 <b>Publish Workflow</b> চালু করা হয়েছে (দৈনিক লিমিট ও স্ট্যাগার্ড নিয়ম মেনে চলবে)।");
    } catch (e) {
      sendFuroraMsg_(chatId, "❌ Publish trigger error: <code>" + escHtml_(e.message) + "</code>");
    }
    return;
  }

  const forceMatch = text.match(/^\/forcepublish(?:@\w+)?\s+(\d+)$/i);
  if (forceMatch) {
    forcePublishRow_(chatId, Number(forceMatch[1]));
    return;
  }

  const schedMatch = text.match(/^\/schedule(?:@\w+)?\s+(\d+)\s+(.+)$/i);
  if (schedMatch) {
    applyScheduleToRow_(chatId, Number(schedMatch[1]), schedMatch[2].trim());
    return;
  }

  if (/^\/idea(?:@\w+)?$/i.test(text)) {
    sendFuroraMsg_(chatId, "🧠 চ্যানেল অ্যানালাইসিস ও অ্যান্টি-ডুপ্লিকেট নিয়ম মিলিয়ে নতুন ইউনিক ভিডিও আইডিয়া তৈরি হচ্ছে...");
    try {
      const res = enqueueFuroraStory_("", true);
      if (res.busy) {
        sendFuroraMsg_(chatId, "⏳ সিস্টেম ব্যস্ত আছে, কিছুক্ষণ পর চেষ্টা করুন।");
      } else {
        sendFuroraMsg_(
          chatId,
          "✅ <b>নতুন ইউনিক ভিডিও কিউতে যুক্ত হয়েছে!</b>\n" +
          "• Row: <b>" + res.rowNum + "</b>\n" +
          "• Title: <b>" + escHtml_(res.title) + "</b>\n" +
          "• Mood: <code>" + escHtml_(res.mood) + "</code>\n" +
          "• Generator: " + (res.dispatched ? "Started 🚀" : "Queued")
        );
      }
    } catch (e) {
      sendFuroraErrorAlert_("Telegram /idea story generation", e, "Command /idea failed; no story was queued.", true);
      sendFuroraMsg_(chatId, "❌ <b>/idea ব্যর্থ হয়েছে।</b> গল্প Queue-তে যোগ হয়নি। উপরের Error Details দেখুন।");
    }
    return;
  }

  if (/^\/make(?:@\w+)?(?:\s|$)/i.test(text)) {
    const topic = text.replace(/^\/make(?:@\w+)?/i, "").trim();
    if (!topic) {
      sendFuroraMsg_(chatId, "⚠️ টপিক লিখুন। উদাহরণ:\n<code>/make Two stray dogs sharing food gently in the park</code>");
      return;
    }
    sendFuroraMsg_(chatId, "⏳ <b>" + escHtml_(topic) + "</b> নিয়ে নিরাপদ অ্যাকশন ও ইমোশনাল স্ক্রিপ্ট তৈরি হচ্ছে...");
    try {
      const res = enqueueFuroraStory_(topic, false);
      if (res.busy) {
        sendFuroraMsg_(chatId, "⏳ সিস্টেম ব্যস্ত আছে, কিছুক্ষণ পর চেষ্টা করুন।");
      } else {
        sendFuroraMsg_(
          chatId,
          "✅ <b>স্ক্রিপ্ট প্রস্তুত ও কিউতে যুক্ত!</b>\n" +
          "• Row: <b>" + res.rowNum + "</b>\n" +
          "• Title: <b>" + escHtml_(res.title) + "</b>\n" +
          "• Generator: " + (res.dispatched ? "Started 🚀" : "Queued")
        );
      }
    } catch (e) {
      sendFuroraErrorAlert_("Telegram /make story generation", e, "Command /make failed; no story was queued. Topic: " + topic, true);
      sendFuroraMsg_(chatId, "❌ <b>/make ব্যর্থ হয়েছে।</b> গল্প Queue-তে যোগ হয়নি। উপরের Error Details দেখুন।");
    }
  }
}

function handleFuroraCallback_(cb) {
  const cbId = cb.id;
  const data = cb.data || "";
  const msg = cb.message;
  if (!msg || !msg.chat) return;

  const chatId = String(msg.chat.id);
  if (chatId !== getFuroraProp_("TELEGRAM_CHAT_ID")) return;

  // Clip Mode approvals are isolated from the legacy Furora_Queue.
  const clipAction = data.match(/^CLIP_(APPROVE|REJECT)_(\d+)$/);
  if (clipAction) {
    const clipRow = Number(clipAction[2]);
    try { answerFuroraCb_(cbId, "Processing..."); } catch (ignored) {}
    const clipLock = LockService.getScriptLock();
    if (!clipLock.tryLock(10000)) return;
    try {
      const clipSheet = getFuroraClipQueueSheet_();
      const clipMap = getFuroraHeaderMap_(clipSheet);
      if (clipRow < 2 || clipRow > clipSheet.getLastRow()) throw new Error("Clip Queue row পাওয়া যায়নি।");
      const batchId = String(clipMap["Batch ID"] ? clipSheet.getRange(clipRow, clipMap["Batch ID"]).getValue() : "");
      const current = String(clipMap["Approval Status"] ? clipSheet.getRange(clipRow, clipMap["Approval Status"]).getValue() : "").toUpperCase();
      if (!batchId) throw new Error("Clip batch ID অনুপস্থিত।");
      if (current !== "PENDING") {
        editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
        sendFuroraMsg_(chatId, "এই Clip ইতোমধ্যে " + (current || "UNKNOWN") + " অবস্থায় আছে।");
        return;
      }
      const isApproved = clipAction[1] === "APPROVE";
      const clipValues = clipSheet.getDataRange().getValues();
      const approvedAt = new Date().toISOString();
      for (let i = 1; i < clipValues.length; i++) {
        if (String(clipValues[i][(clipMap["Batch ID"] || 1) - 1]) !== batchId) continue;
        const existingApproval = String(clipValues[i][(clipMap["Approval Status"] || 1) - 1] || "").toUpperCase();
        if (existingApproval !== "PENDING") continue;
        if (clipMap["Approval Status"]) clipSheet.getRange(i + 1, clipMap["Approval Status"]).setValue(isApproved ? "APPROVED" : "REJECTED");
        if (isApproved && clipMap["Approved At (UTC)"]) clipSheet.getRange(i + 1, clipMap["Approved At (UTC)"]).setValue(approvedAt);
        if (clipMap["Status"]) clipSheet.getRange(i + 1, clipMap["Status"]).setValue(isApproved ? "EDIT_APPROVED" : "REJECTED");
      }
      // Approval archives the exact reviewed preview in a durable GitHub Release.
      // Clip Mode remains isolated from the legacy Story Queue and publisher.
      if (isApproved) {
        try {
          triggerFuroraWorkflow_("clip_release.yml", { batch_id: batchId });
          for (let i = 1; i < clipValues.length; i++) {
            if (String(clipValues[i][(clipMap["Batch ID"] || 1) - 1]) !== batchId) continue;
            if (clipMap["Status"]) clipSheet.getRange(i + 1, clipMap["Status"]).setValue("ARCHIVE_QUEUED");
            if (clipMap["Last Error"]) clipSheet.getRange(i + 1, clipMap["Last Error"]).clearContent();
          }
          editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
          sendFuroraMsg_(chatId, "✅ Clip edit APPROVED। ভিডিও GitHub Release-এ সংরক্ষণ করে একই Furora_Queue-তে যুক্ত করার কাজ শুরু হয়েছে। এরপর আগের Shorts Publisher-এর schedule অনুযায়ী যাবে।\n\nনিরাপত্তার জন্য নতুন Clip row-তে Compliance Status প্রথমে REVIEW থাকবে। ফুটেজের অধিকার/লাইসেন্স ও disclosure যাচাই করে PASS না করা পর্যন্ত কোনো প্ল্যাটফর্মে প্রকাশ হবে না।");
        } catch (archiveErr) {
          const detail = String(archiveErr && archiveErr.message ? archiveErr.message : archiveErr).substring(0, 500);
          for (let i = 1; i < clipValues.length; i++) {
            if (String(clipValues[i][(clipMap["Batch ID"] || 1) - 1]) !== batchId) continue;
            if (clipMap["Status"]) clipSheet.getRange(i + 1, clipMap["Status"]).setValue("ARCHIVE_ERROR");
            if (clipMap["Approval Status"]) clipSheet.getRange(i + 1, clipMap["Approval Status"]).setValue("PENDING");
            if (clipMap["Last Error"]) clipSheet.getRange(i + 1, clipMap["Last Error"]).setValue(detail);
          }
          sendFuroraMsg_(chatId, "⚠️ ভিডিও অনুমোদিত হয়েছে, কিন্তু GitHub Release dispatch ব্যর্থ হয়েছে। আবার চেষ্টা করতে Apps Script/GitHub dispatch error দেখুন।\n" + detail);
          sendFuroraErrorAlert_("Clip Release archive dispatch", archiveErr, batchId);
        }
      } else {
        editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
        sendFuroraMsg_(chatId, "❌ Clip edit REJECTED। কোনো Release তৈরি বা প্রকাশ করা হবে না।");
      }
    } finally {
      clipLock.releaseLock();
    }
    return;
  }

  const m = data.match(/^(APPROVE|FORCE|SCHEDULE|REGEN|REJECT|RETRY|STOPRETRY)_(\d+)$/);
  if (!m) {
    try { answerFuroraCb_(cbId, "OK"); } catch (ignored) {}
    return;
  }

  const action = m[1];
  const rowNum = Number(m[2]);

  try { answerFuroraCb_(cbId, "Processing..."); } catch (ignored) {}

  const lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) return;

  try {
    const sheet = getQueueSheet_();
    if (rowNum < 2 || rowNum > sheet.getLastRow()) return;

    if (action === "SCHEDULE") {
      CacheService.getScriptCache().put("fh_sched_row_" + chatId, String(rowNum), 600);
      setQueueCells_(sheet, rowNum, { "Telegram Message ID": msg.message_id });
      editFuroraMarkup_(chatId, msg.message_id, {
        inline_keyboard: [[{ text: "⏰ নিচে সময় লিখুন (যেমন: 2026-12-01 20:00 UTC বা 9:30 PM BD)", callback_data: "NOOP" }]]
      });
      return;
    }

    if (action === "FORCE") {
      editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
      forcePublishRow_(chatId, rowNum);
      return;
    }

    if (action === "REGEN") {
      // Regeneration is allowed only for a failed row with no published/released
      // asset. Never reset an approved/published row or create a duplicate release.
      const regenMap = getQueueHeaderMap_(sheet);
      const regenStatus = regenMap["Status"]
        ? String(sheet.getRange(rowNum, regenMap["Status"]).getValue()).trim().toUpperCase()
        : "";
      const releaseId = regenMap["Release ID"]
        ? String(sheet.getRange(rowNum, regenMap["Release ID"]).getValue()).trim()
        : "";
      const videoUrl = regenMap["Video URL"]
        ? String(sheet.getRange(rowNum, regenMap["Video URL"]).getValue()).trim()
        : "";
      if (regenStatus !== "ERROR" || releaseId || videoUrl) {
        sendFuroraMsg_(chatId,
          "⚠️ Row " + rowNum + " পুনরায় Generate করা হয়নি। শুধু ERROR এবং কোনো Release/Video URL নেই—এমন Row নিরাপদে regenerate করা যাবে।");
        editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
        return;
      }
      setQueueCells_(sheet, rowNum, {
        "Status": "SCRIPT_READY",
        "Video Status": "PENDING",
        "Approval Status": "PENDING",
        "Last Error": ""
      });
      // Always dispatch the exact selected row; never let the runner pick
      // another SCRIPT_READY row from the queue.
      try {
        triggerFuroraWorkflow_(
          FURORA_CONFIG.GITHUB_GENERATE_WORKFLOW,
          { row_number: String(rowNum) }
        );
        // triggerFuroraWorkflow_ throws on any non-204 response and returns
        // true on HTTP 204; treat the non-throwing dispatch as accepted.
        markScheduledWorkflowDispatch_("generate");
      } catch (dispatchErr) {
        // Leave SCRIPT_READY for the normal scheduler to safely dispatch later.
        setQueueCells_(sheet, rowNum, {
          "Last Error": "REGEN dispatch pending scheduler retry: " +
            String(dispatchErr.message || dispatchErr).substring(0, 500)
        });
        sendFuroraErrorAlert_("Telegram regenerate dispatch", dispatchErr, "Queue row " + rowNum);
      }
      editFuroraMarkup_(chatId, msg.message_id, {
        inline_keyboard: [[{ text: "🔄 Regeneration queued for Row " + rowNum, callback_data: "NOOP" }]]
      });
      return;
    }

    if (action === "STOPRETRY") {
      editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
      sendFuroraMsg_(chatId, "🛑 Row " + rowNum + " এর video retry বন্ধ রাখা হয়েছে। Queue row অপরিবর্তিত আছে।");
      return;
    }

    if (action === "RETRY") {
      const props = PropertiesService.getScriptProperties();
      const retryKey = "FURORA_CLIP_RETRY_" + rowNum;
      const attempts = Number(props.getProperty(retryKey) || "0");
      const map = getQueueHeaderMap_(sheet);
      const currentStatus = map["Status"] ? String(sheet.getRange(rowNum, map["Status"]).getValue()).trim().toUpperCase() : "";
      if (currentStatus !== "ERROR") {
        sendFuroraMsg_(chatId, "⚠️ Row " + rowNum + " এখন ERROR অবস্থায় নেই; duplicate retry চালানো হয়নি।");
        return;
      }
      if (attempts >= 5) {
        sendFuroraMsg_(chatId, "⛔ Row " + rowNum + " এর সর্বোচ্চ ৫টি নতুন-story retry শেষ।");
        editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
        return;
      }

      // Generate and originality-check a fresh story first, then replace this
      // ERROR row in place. The old story remains preserved in Story History.
      try {
        const oldTopic = String(map["Story Topic"] ? sheet.getRange(rowNum, map["Story Topic"]).getValue() : "").trim();
        const oldTitle = String(map["Shorts Title"] ? sheet.getRange(rowNum, map["Shorts Title"]).getValue() : "").trim();
        const oldVoiceover = String(map["Voiceover Script"] ? sheet.getRange(rowNum, map["Voiceover Script"]).getValue() : "").trim();
        if (!oldTopic && !oldTitle && !oldVoiceover) {
          throw new Error("Failed story details are missing; safe retry cannot build a related fresh concept.");
        }
        const retrySeed = [
          "RETRY REMAKE REQUEST: Create a new, footage-feasible Furora Haven story inspired only by the broad emotional intent of this failed episode. Do not reuse its exact plot, hook, action sequence, animal roles, props, reveal, or ending. Prefer ONE primary animal species for the entire short; use a second species only if ordinary footage of that exact interaction is commonly available. Use common searchable behavior (running, playing, walking, swimming, grooming, stretching, looking, parent-young behavior) and ordinary settings. Do not name a precise breed, individual, prop, or location unless it is essential and commonly filmed. Make the story materially distinct from every story in the Queue and Story History, including this failed story.",
          "FAILED STORY TOPIC: " + oldTopic,
          "FAILED STORY TITLE: " + oldTitle,
          "FAILED STORY NARRATION: " + oldVoiceover
        ].join("\\n");
        // Keep the old story in the archive/avoid-list while replacing this same
        // ERROR row only after a new candidate passes originality and compliance.
        const result = enqueueFuroraStoryCore_(retrySeed, false, rowNum);
        if (!result || result.busy || !result.rowNum) {
          throw new Error("নতুন story Queue-তে তৈরি করা যায়নি।");
        }
        props.setProperty(retryKey, String(attempts + 1));
        const dispatchText = result.dispatched
          ? "ভিডিও জেনারেশন শুরু হয়েছে 🚀"
          : "নতুন গল্প Queue-তে তৈরি হয়েছে, তবে workflow dispatch নিশ্চিত হয়নি।";
        editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [[{
          text: "✅ Row " + result.rowNum + " Updated",
          callback_data: "NOOP"
        }]] });
        sendFuroraMsg_(chatId,
          "🔁 <b>Retry: একই Queue Row-তে নতুন ইউনিক গল্প সেভ হয়েছে</b>\n\n" +
          "ব্যর্থ Queue Row <b>" + rowNum + "</b> একই আইডিয়া থেকে নতুনভাবে তৈরি, ফুটেজ-উপযোগী ইউনিক গল্প দিয়ে আপডেট হয়েছে। পুরোনো গল্প Story History-তে সংরক্ষিত।\n" +
          "নতুন, originality-checked গল্প: <b>Row " + result.rowNum + "</b>\n" +
          "Title: <b>" + escHtml_(result.title || "Furora Haven story") + "</b>\n" +
          dispatchText + "\n\n" +
          "নতুন ভিডিও প্রস্তুত হলে Telegram preview আসবে।");
      } catch (retryErr) {
        sendFuroraErrorAlert_("Telegram new-story retry", retryErr, "Failed row " + rowNum);
        sendFuroraMsg_(chatId, "❌ নতুন গল্প তৈরি/dispatch করা যায়নি। Queue row-এর আগের ডেটা অপরিবর্তিত আছে। Details: <code>" +
          escHtml_(String(retryErr.message || retryErr).substring(0, 500)) + "</code>");
      }
      return;
    }

    const isApprove = action === "APPROVE";
    setQueueCells_(sheet, rowNum, {
      "Approval Status": isApprove ? "APPROVED" : "REJECTED",
      "Status": isApprove ? "APPROVED" : "REJECTED",
      "Telegram Message ID": msg.message_id
    });

    if (isApprove) {
      try {
        // Approval only queues the episode. The scheduled tick dispatches it when due.
        editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
        sendFuroraMsg_(chatId, "✅ Row " + rowNum + " APPROVED। নির্ধারিত Queue Slot-এ একটির পর একটি প্রকাশ হবে।");
      } catch (notifyErr) {
        console.error("Approval notification error: " + notifyErr.message);
      }
    } else {
      editFuroraMarkup_(chatId, msg.message_id, { inline_keyboard: [] });
      sendFuroraMsg_(chatId, "❌ Row " + rowNum + " REJECTED।");
    }
  } catch (callbackErr) {
    sendFuroraErrorAlert_("Telegram callback " + action + " row " + rowNum, callbackErr);
  } finally {
    lock.releaseLock();
  }
}

function forcePublishRow_(chatId, rowNum) {
  const sheet = getQueueSheet_();
  if (rowNum < 2 || rowNum > sheet.getLastRow()) {
    sendFuroraMsg_(chatId, "⚠️ Row " + rowNum + " পাওয়া যায়নি।");
    return;
  }
  setQueueCells_(sheet, rowNum, {
    "Approval Status": "APPROVED",
    "Status": "FORCE_PUBLISH",
    "Last Error": ""
  });
  try {
    triggerFuroraWorkflow_(FURORA_CONFIG.GITHUB_PUBLISH_WORKFLOW, { force_row: String(rowNum) });
    sendFuroraMsg_(chatId, "⚡ <b>Force Publish</b> dispatch হয়েছে — Row <b>" + rowNum + "</b>। Compliance PASS থাকলে তাৎক্ষণিক প্রকাশের চেষ্টা হবে।");
  } catch (e) {
    setQueueCells_(sheet, rowNum, { "Last Error": "Force dispatch failed: " + String(e.message || e).substring(0, 700) });
    sendFuroraMsg_(chatId, "❌ Force Publish শুরু হয়নি: <code>" + escHtml_(e.message) + "</code>");
  }
}

function applyScheduleToRow_(chatId, rowNum, rawTimeStr) {
  const sheet = getQueueSheet_();
  if (rowNum < 2 || rowNum > sheet.getLastRow()) {
    sendFuroraMsg_(chatId, "⚠️ Row " + rowNum + " পাওয়া যায়নি।");
    return true;
  }

  const cleaned = String(rawTimeStr || "").trim();
  let targetUtcStr = "";

  const utcMatch = cleaned.match(/^(\d{4}-\d{2}-\d{2})\s+(\d{1,2}:\d{2})(?:\s*UTC)?$/i);
  if (utcMatch) {
    const parts = utcMatch[2].split(":");
    const hh = String(Number(parts[0])).padStart(2, "0");
    targetUtcStr = `${utcMatch[1]} ${hh}:${parts[1]} UTC`;
  } else {
    const bdDigits = cleaned.replace(/[০-৯]/g, d => "০১২৩৪৫৬৭৮৯".indexOf(d));
    const timeMatch = bdDigits.match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)?/i);
    if (!timeMatch) {
      sendFuroraMsg_(chatId, "⚠️ সময় বুঝতে পারিনি। লিখুন: <code>2026-12-01 19:30 UTC</code> অথবা <code>9:30 PM</code>");
      return false;
    }
    let hr = Number(timeMatch[1]);
    const min = timeMatch[2] ? Number(timeMatch[2]) : 0;
    const ap = (timeMatch[3] || "").toLowerCase();
    if (ap === "pm" && hr < 12) hr += 12;
    if (ap === "am" && hr === 12) hr = 0;

    const nowUtc = new Date();
    const nowBd = new Date(nowUtc.getTime() + 6 * 3600 * 1000);
    let dtUtc = new Date(Date.UTC(nowBd.getUTCFullYear(), nowBd.getUTCMonth(), nowBd.getUTCDate(), hr - 6, min, 0));
    if (/tomorrow|কাল/i.test(bdDigits) || dtUtc.getTime() <= nowUtc.getTime()) {
      dtUtc = new Date(dtUtc.getTime() + 24 * 3600 * 1000);
    }
    targetUtcStr = Utilities.formatDate(dtUtc, "UTC", "yyyy-MM-dd HH:mm") + " UTC";
  }

  setQueueCells_(sheet, rowNum, {
    "Approval Status": "SCHEDULED",
    "Status": "SCHEDULED",
    "Target Publish Slot (UTC)": targetUtcStr
  });

  sendFuroraMsg_(chatId, "⏰ Row <b>" + rowNum + "</b> শিডিউল হয়েছে: <b>" + targetUtcStr + "</b>");
  return true;
}

function escHtml_(s) {
  return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function getFuroraErrorGuidance_(stage, detail) {
  const s = String(stage || "").toLowerCase();
  const d = String(detail || "").toLowerCase();
  if (/story structure auto-repair|story structure gate/.test(d)) return {
    system: "৩টি Scene-এ স্বয়ংক্রিয়ভাবে ঠিক করার চেষ্টা হয়েছে; নিরাপদে ঠিক করা যায়নি বলে Queue-তে পাঠানো বন্ধ রাখা হয়েছে।",
    user: "Telegram-এ /idea একবার পাঠান। একই Error আবার এলে Apps Script-এ সর্বশেষ main কোড Sync হয়েছে কি না নিশ্চিত করুন এবং সম্পূর্ণ Error Details পাঠান।"
  };
  if (/originality gate/.test(d)) return {
    system: "৫টি নতুন চেষ্টা করেও যথেষ্ট আলাদা গল্প পাওয়া যায়নি; Queue-তে কিছু যোগ করা হয়নি।",
    user: "একবার /idea পাঠান। আবার হলে /make দিয়ে সম্পূর্ণ ভিন্ন গল্পের বিষয় দিন। Originality Gate Skip করবেন না।"
  };
  if (/safety|compliance|policy/.test(d)) return {
    system: "Safety/Compliance যাচাই ব্যর্থ; গল্প বা ভিডিও অনুমোদন করা হয়নি।",
    user: "গল্পটি Approve করবেন না। ঝুঁকিপূর্ণ ঘটনা বাদ দিয়ে নতুন নিরাপদ ধারণার জন্য /idea পাঠান।"
  };
  if (/http 408|http 429|http 500|http 502|http 503|http 504|timed out|timeout|service unavailable|temporarily unavailable/.test(d)) return {
    system: "সাময়িক API/সার্ভার সমস্যায় সীমিত Retry করা হয়েছে; ব্যর্থতা থাকায় কাজ থেমেছে।",
    user: "২–৫ মিনিট অপেক্ষা করে /idea একবার পাঠান। একই Error হলে Gemini API quota/status পরীক্ষা করে এই Details পাঠান।"
  };
  if (/api key|unauthorized|http 401|http 403|permission denied/.test(d)) return {
    system: "Authentication/Permission সমস্যা; কোনো যাচাই পাশ করিয়ে দেওয়া হয়নি।",
    user: "Apps Script → Project Settings → Script Properties-এ প্রয়োজনীয় key/token ও Permission পরীক্ষা করুন। কোনো Secret Telegram বা Chat-এ পাঠাবেন না।"
  };
  if (/pixabay keyword|keyword gate/.test(d)) return {
    system: "Keyword repair ব্যর্থ; অপ্রাসঙ্গিক footage ব্যবহার করা হয়নি।",
    user: "একবার /idea পাঠান। আবার হলে Apps Script-এর সর্বশেষ main কোড Sync হয়েছে কি না পরীক্ষা করে Error Details পাঠান।"
  };
  if (/github.*dispatch|workflow dispatch/.test(s + " " + d)) return {
    system: "গল্প Queue-তে থাকতে পারে, কিন্তু GitHub video workflow শুরু হয়নি।",
    user: "GitHub token, repository Actions permission ও workflow filename পরীক্ষা করুন। Queue row-এর Status দেখুন; duplicate /idea পাঠাবেন না।"
  };
  return {
    system: "কাজটি নিরাপদভাবে সম্পন্ন হয়নি; ব্যর্থ কোনো যাচাই Skip করা হয়নি।",
    user: "প্রথমে Error Details অনুযায়ী সংশ্লিষ্ট API/Permission/Configuration পরীক্ষা করুন। তারপর একবার /idea বা /make চালান। একই Error হলে সম্পূর্ণ Telegram Error message পাঠান।"
  };
}

function sendFuroraErrorAlert_(stage, err, extra, forceForCommand) {
  try {
    const chatId = getFuroraProp_("TELEGRAM_CHAT_ID");
    if (!chatId) { console.error("Telegram error alert skipped: TELEGRAM_CHAT_ID is missing. Stage=" + stage); return; }
    const detail = String(err && err.message ? err.message : err || "Unknown error").substring(0, 1800);
    const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(stage || "unknown") + "|" + detail);
    const key = "fh_err_" + Utilities.base64EncodeWebSafe(digest).substring(0, 28);
    const cache = CacheService.getScriptCache();
    if (!forceForCommand && cache.get(key)) return;
    cache.put(key, "1", 900);
    const when = Utilities.formatDate(new Date(), "UTC", "yyyy-MM-dd HH:mm:ss 'UTC'");
    const guidance = getFuroraErrorGuidance_(stage, detail);
    const message = "🚨 <b>Furora Haven System Error</b>\n" +
      "• <b>Stage:</b> " + escHtml_(String(stage || "Unknown").substring(0, 180)) + "\n" +
      "• <b>Time:</b> " + when + "\n" +
      (extra ? "• <b>Context:</b> " + escHtml_(String(extra).substring(0, 250)) + "\n" : "") +
      "• <b>Details:</b> <code>" + escHtml_(detail).substring(0, 2600) + "</code>\n\n" +
      "🛠 <b>System action:</b> " + escHtml_(guidance.system) + "\n" +
      "➡️ <b>আপনার করণীয়:</b> " + escHtml_(guidance.user) + "\n\n" +
      "Originality/Safety যাচাই ব্যর্থ হলে গল্প Queue-তে অনুমোদন করা হবে না।";
    sendFuroraMsg_(chatId, message);
  } catch (notifyErr) {
    console.error("Could not send Telegram error alert: " + String(notifyErr && notifyErr.message ? notifyErr.message : notifyErr));
  }
}

function sendFuroraMsg_(chatId, text, replyMarkup) {
  const token = getFuroraProp_("TELEGRAM_BOT_TOKEN");
  const payload = { chat_id: String(chatId), text: text, parse_mode: "HTML" };
  if (replyMarkup) payload.reply_markup = replyMarkup;
  const resp = UrlFetchApp.fetch("https://api.telegram.org/bot" + token + "/sendMessage", {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify(payload),
    muteHttpExceptions: true
  });
  return JSON.parse(resp.getContentText());
}

function answerFuroraCb_(cbId, text) {
  const token = getFuroraProp_("TELEGRAM_BOT_TOKEN");
  UrlFetchApp.fetch("https://api.telegram.org/bot" + token + "/answerCallbackQuery", {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify({ callback_query_id: cbId, text: text || "" }),
    muteHttpExceptions: true
  });
}

function editFuroraMarkup_(chatId, messageId, replyMarkup) {
  const token = getFuroraProp_("TELEGRAM_BOT_TOKEN");
  UrlFetchApp.fetch("https://api.telegram.org/bot" + token + "/editMessageReplyMarkup", {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify({
      chat_id: String(chatId),
      message_id: Number(messageId),
      reply_markup: replyMarkup || { inline_keyboard: [] }
    }),
    muteHttpExceptions: true
  });
}

// আজকের দৈনিক লিমিট ও স্লট গ্যাপ অনুযায়ী নতুন অটো-জেনারেশন প্রয়োজন কি না যাচাই করবে
function isDueForDailySlotGen_(createdToday, targetDailyCount) {
  if (createdToday >= targetDailyCount) return false;
  const props = PropertiesService.getScriptProperties();
  const lastMs = Number(props.getProperty("FURORA_LAST_AUTO_GEN_MS") || "0");
  if (!lastMs) return true;
  const gapHours = targetDailyCount >= 3 ? 5 : 8;
  return (Date.now() - lastMs) >= gapHours * 3600 * 1000;
}

function markDailySlotGenDone_() {
  PropertiesService.getScriptProperties().setProperty("FURORA_LAST_AUTO_GEN_MS", String(Date.now()));
}

// Return the next configured peak window in UTC. Existing windows are read from
// Furora_Settings > peak_windows_utc, e.g. 14:00,18:30,22:30.
function getNextPeakSlotUtc_(rawWindows, now) {
  const base = now || new Date();
  const windows = String(rawWindows || "14:00,18:30,22:30").split(",")
    .map(v => v.trim()).filter(v => /^([01]?\d|2[0-3]):[0-5]\d$/.test(v));
  if (!windows.length) throw new Error("peak_windows_utc-তে বৈধ সময় নেই। উদাহরণ: 14:00,18:30,22:30");
  const candidates = [];
  for (let day = 0; day <= 2; day++) {
    const d = new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth(), base.getUTCDate() + day));
    windows.forEach(w => {
      const parts = w.split(":").map(Number);
      const candidate = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), parts[0], parts[1], 0));
      if (candidate.getTime() >= base.getTime() + 5 * 60 * 1000) candidates.push(candidate);
    });
  }
  candidates.sort((a, b) => a - b);
  if (!candidates.length) throw new Error("পরবর্তী Peak Time পাওয়া যায়নি।");
  return Utilities.formatDate(candidates[0], "UTC", "yyyy-MM-dd HH:mm") + " UTC";
}

// ============================================================
// AUTONOMOUS DAILY GENERATOR + AUTO-PUBLISHER TICK
// ============================================================

function getNextQueuePublishSlot_(sheet, map, rawWindows, now) {
  const base = now || new Date();
  const lastRow = sheet.getLastRow();
  let latest = null;
  if (lastRow >= 2) {
    const rows = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn()).getValues();
    rows.forEach(r => {
      const st = String(r[map["Status"] - 1] || "").trim().toUpperCase();
      if (st !== "SCHEDULED") return;
      const raw = String(r[map["Target Publish Slot (UTC)"] - 1] || "").replace(" UTC", "").trim();
      const d = raw ? new Date(raw.replace(" ", "T") + ":00Z") : null;
      if (d && !isNaN(d.getTime()) && (!latest || d > latest)) latest = d;
    });
  }
  const gap = Math.max(15, Number(getSettingsMap_().stagger_minutes || FURORA_CONFIG.DEFAULT_STAGGER_MINUTES));
  // First approved episode uses the next configured peak window. Every later
  // approved episode is placed exactly one stagger interval after the last slot.
  if (latest) {
    const anchor = latest.getTime() > base.getTime() ? latest : base;
    const next = new Date(anchor.getTime() + gap * 60000);
    return Utilities.formatDate(next, "UTC", "yyyy-MM-dd HH:mm") + " UTC";
  }
  return getNextPeakSlotUtc_(rawWindows, base);
}

// Prevent the five-minute scheduler from dispatching the same workflow repeatedly
// while GitHub Actions is still starting or updating the queue row.
function dispatchScheduledWorkflowOnce_(kind) {
  const isPublish = kind === "publish";
  const workflow = isPublish ? FURORA_CONFIG.GITHUB_PUBLISH_WORKFLOW : FURORA_CONFIG.GITHUB_GENERATE_WORKFLOW;
  const propKey = isPublish ? "FURORA_LAST_SCHEDULED_PUBLISH_DISPATCH_MS" : "FURORA_LAST_SCHEDULED_GENERATE_DISPATCH_MS";
  const props = PropertiesService.getScriptProperties();
  const lastMs = Number(props.getProperty(propKey) || "0");
  const cooldownMs = isPublish ? 10 * 60 * 1000 : 15 * 60 * 1000;
  if (lastMs && Date.now() - lastMs < cooldownMs) {
    Logger.log("Scheduled " + kind + " dispatch skipped: cooldown is active.");
    return false;
  }
  const dispatched = triggerFuroraWorkflow_(workflow);
  if (dispatched) props.setProperty(propKey, String(Date.now()));
  return dispatched;
}

function markScheduledWorkflowDispatch_(kind) {
  const propKey = kind === "publish"
    ? "FURORA_LAST_SCHEDULED_PUBLISH_DISPATCH_MS"
    : "FURORA_LAST_SCHEDULED_GENERATE_DISPATCH_MS";
  PropertiesService.getScriptProperties().setProperty(propKey, String(Date.now()));
}

function scheduledFuroraTick() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) return;
  try {
    scheduledFuroraTickCore_();
  } catch (tickErr) {
    sendFuroraErrorAlert_("Scheduled queue/publishing tick", tickErr);
    throw tickErr;
  } finally {
    lock.releaseLock();
  }
}

function scheduledFuroraTickCore_() {
    const sheet = getQueueSheet_();
    const map = getQueueHeaderMap_(sheet);
    const settings = getSettingsMap_();
    const dailyLimit = Math.min(Number(settings.daily_publish_limit || 2), Number(settings.max_daily_cap || 3));
    const autoGenOn = String(settings.auto_generate_daily || "ON").toUpperCase() === "ON";
    const autoPubOn = String(settings.auto_publish_mode || "OFF").toUpperCase() === "ON";

    const usedToday = getPublishedTodayCount_(sheet, map);
    const createdToday = getCreatedOrActiveTodayCount_(sheet, map);

    // ১. প্রতিদিন (UTC) dailyLimit (ডিফল্ট ২) পর্যন্ত ইউএস অডিয়েন্স রিসার্চ করে নতুন স্ক্রিপ্ট ও ভিডিও তৈরি
    if (autoGenOn && isDueForDailySlotGen_(createdToday, dailyLimit)) {
      try {
        const res = enqueueFuroraStoryCore_("", true);
        if (res && !res.busy) {
          markDailySlotGenDone_();
          sendFuroraMsg_(
            getFuroraProp_("TELEGRAM_CHAT_ID"),
            "🤖 <b>Daily Auto Story (" + (createdToday + 1) + "/" + dailyLimit + ") Ready:</b>\n" +
            "• Row: <b>" + res.rowNum + "</b>\n" +
            "• Title: <b>" + escHtml_(res.title) + "</b>\n" +
            "• Mood: <code>" + escHtml_(res.mood) + "</code>\n" +
            "• Status: ভিডিও তৈরির পাইপলাইনে পাঠানো হয়েছে, রেডি হলে টেলিগ্রামে প্রিভিউ পাবেন।"
          );
        }
      } catch (genErr) {
        console.error("Auto-generate error: " + genErr.message);
        sendFuroraErrorAlert_("Scheduled automatic story generation", genErr);
      }
    }

    const lastRow = sheet.getLastRow();
    if (lastRow < 2) return;
    const rows = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn()).getValues();

    let hasScriptReady = false;
    let hasDuePublish = false;
    const nowUtc = new Date();

    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const rowNum = i + 2;
      const st = String(r[map["Status"] - 1] || "").trim();
      const vidSt = String(r[map["Video Status"] - 1] || "").trim();
      const slotStr = String(r[map["Target Publish Slot (UTC)"] - 1] || "").trim().replace(" UTC", "");

      if (st === "SCRIPT_READY") hasScriptReady = true;

      // Auto-Publish ON হলে APPROVED rows scheduler-এ যাবে। OFF থাকলে
      // scheduler কোনো approved row নিজে থেকে schedule/publish করবে।
      if (autoPubOn && st === "APPROVED" && usedToday < dailyLimit) {
        // Every approved episode gets a unique queue slot; existing scheduled rows
        // reserve their place, so approving a batch never publishes them together.
        const queueSlot = getNextQueuePublishSlot_(sheet, map, settings.peak_windows_utc, nowUtc);
        setQueueCells_(sheet, rowNum, {
          "Approval Status": "SCHEDULED",
          "Status": "SCHEDULED",
          "Target Publish Slot (UTC)": queueSlot
        });
      } else if (autoPubOn && st === "SCHEDULED" && usedToday < dailyLimit && slotStr) {
        const dt = new Date(slotStr.replace(" ", "T") + ":00Z");
        if (!isNaN(dt.getTime()) && nowUtc >= dt) {
          hasDuePublish = true;
        }
      }
    }

    if (hasScriptReady) {
      dispatchScheduledWorkflowOnce_("generate");
    }
    if (hasDuePublish) {
      dispatchScheduledWorkflowOnce_("publish");
    }
}

// ============================================================
// POLLING MODE (NO WEB APP / NO WEBHOOK — FOR 1-MIN TRIGGER)
// ============================================================

function disableWebhookForPolling() {
  const token = getFuroraProp_("TELEGRAM_BOT_TOKEN");
  const resp = UrlFetchApp.fetch(
    "https://api.telegram.org/bot" + token + "/deleteWebhook?drop_pending_updates=false",
    { muteHttpExceptions: true }
  );
  Logger.log("deleteWebhook response: " + resp.getContentText());
}

function pollTelegramUpdates_() {
  // A transient Telegram/Apps Script network error must not stop the main scheduler.
  const token = getFuroraProp_("TELEGRAM_BOT_TOKEN");
  if (!token) {
    console.error("Telegram polling skipped: TELEGRAM_BOT_TOKEN Script Property is missing.");
    return;
  }

  const props = PropertiesService.getScriptProperties();
  const lastOffset = Number(props.getProperty("FURORA_TG_OFFSET") || "0");
  const url =
    "https://api.telegram.org/bot" + token +
    "/getUpdates?timeout=0&allowed_updates=" +
    encodeURIComponent(JSON.stringify(["message", "callback_query"])) +
    (lastOffset > 0 ? "&offset=" + (lastOffset + 1) : "");

  let resp;
  try {
    resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
  } catch (fetchErr) {
    // Never log the request URL: it contains the private bot token.
    console.error("Telegram getUpdates network error; will retry on the next runner: " +
      String(fetchErr && fetchErr.message ? fetchErr.message : fetchErr));
    sendFuroraErrorAlert_("Telegram polling network request", fetchErr);
    return;
  }

  const responseCode = resp.getResponseCode();
  const responseText = resp.getContentText();
  if (responseCode !== 200) {
    // Telegram commonly returns 401 for an invalid token, 409 for webhook/polling
    // conflicts, and 429 for rate limits. Do not expose the token in logs.
    const pollErr = new Error("Telegram getUpdates HTTP " + responseCode + ": " + String(responseText || "").substring(0, 500));
    console.error(pollErr.message);
    sendFuroraErrorAlert_("Telegram polling API", pollErr);
    return;
  }

  let data;
  try {
    data = JSON.parse(responseText);
  } catch (parseErr) {
    console.error("Telegram getUpdates returned invalid JSON: " + parseErr.message);
    sendFuroraErrorAlert_("Telegram polling JSON parse", parseErr);
    return;
  }
  if (!data || data.ok !== true || !Array.isArray(data.result) || data.result.length === 0) return;

  const cache = CacheService.getScriptCache();
  let maxProcessedId = lastOffset;
  for (let i = 0; i < data.result.length; i++) {
    const update = data.result[i];
    const updateId = Number(update.update_id);
    if (!Number.isFinite(updateId)) continue;
    const cacheKey = "fh_upd_" + updateId;

    // A cached update was already handled successfully in an earlier run.
    if (cache.get(cacheKey)) {
      maxProcessedId = Math.max(maxProcessedId, updateId);
      continue;
    }

    try {
      if (update.message && (update.message.text || update.message.video || update.message.document)) {
        handleFuroraMessage_(update.message);
      }
      if (update.callback_query) {
        handleFuroraCallback_(update.callback_query);
      }
      // Cache only after successful handling. If a handler throws, leave this
      // update unacknowledged so Telegram can deliver it again next run.
      cache.put(cacheKey, "1", FURORA_CONFIG.UPDATE_CACHE_SECONDS);
      maxProcessedId = Math.max(maxProcessedId, updateId);
    } catch (err) {
      console.error("Telegram update " + updateId + " handling failed; will retry: " +
        String(err && err.message ? err.message : err));
      sendFuroraErrorAlert_("Telegram update handler", err, "Update ID " + updateId);
      break;
    }
  }

  if (maxProcessedId > lastOffset) {
    props.setProperty("FURORA_TG_OFFSET", String(maxProcessedId));
  }
}

function furoraOneMinuteRunner() {
  let shouldRunTick = false;
  // UserLock serializes polling without blocking handlers that need ScriptLock.
  const lock = LockService.getUserLock();
  if (!lock.tryLock(5000)) return;
  try {
    try {
      pollTelegramUpdates_();
      dispatchPendingFuroraClipBatches_();
    } catch (pollErr) {
      // Keep scheduled generation/publishing alive even if Telegram polling fails.
      console.error("Telegram polling failed; scheduler will continue: " +
        String(pollErr && pollErr.message ? pollErr.message : pollErr));
      sendFuroraErrorAlert_("One-minute runner Telegram polling", pollErr);
    }
    const props = PropertiesService.getScriptProperties();
    const nowMs = Date.now();
    const lastTick = Number(props.getProperty("FURORA_LAST_TICK_MS") || "0");
    if (nowMs - lastTick >= 5 * 60 * 1000) {
      props.setProperty("FURORA_LAST_TICK_MS", String(nowMs));
      shouldRunTick = true;
    }
  } finally {
    lock.releaseLock();
  }
  // Run after releasing the polling lock; scheduledFuroraTick obtains its own lock.
  if (shouldRunTick) scheduledFuroraTick();
}


// Run this ONCE manually after saving the Apps Script. It installs the
// one-minute runner needed for Telegram polling, daily generation and due-time checks.
function installFuroraAutomationTrigger() {
  const triggers = ScriptApp.getProjectTriggers();
  triggers.forEach(t => {
    if (t.getHandlerFunction() === "furoraOneMinuteRunner") ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger("furoraOneMinuteRunner").timeBased().everyMinutes(1).create();
  Logger.log("Furora one-minute automation trigger installed.");
}


/*
FURORA ORIGINALITY ENGINE NOTES
- Run setupFuroraSheet() ONCE only if the project sheets are not initialized; this version preserves existing settings and rows.
- It creates Furora_Story_History and Furora_Originality_Check without clearing existing data.
- Every candidate is screened against the complete Queue + Story History archive using token Jaccard plus an independent Gemini semantic comparison of the closest matches.
- Candidates above 20% screening score are rejected and regenerated, up to 5 attempts. If the semantic audit fails, generation fails closed and no video is queued.
- Similarity scores are heuristic AI screening, not a guarantee of absolute uniqueness or copyright clearance.
- Run runFuroraOriginalitySelfTest() manually to test the local lexical comparison only.
- v3 originality update: compares against all Queue and Story History rows, expands the recent avoid-list, and explicitly blocks repeated title frames/prefixes such as 'The Backyard ...'. Scores remain heuristic, not proof of absolute uniqueness.
- Compliance preflight: deterministic text/metadata risk checks plus originality result; copyright status remains REVIEW until the operator confirms asset rights in Furora_Settings > asset_rights_confirmation by setting CONFIRMED_ORIGINAL_OR_LICENSED. This is not a platform approval or a scan of the final rendered video/audio.
- Publishing eligibility is checked per queue row by the GitHub publisher. Historical or unrelated REVIEW rows must not block a compliant approved row. The publisher independently requires Compliance Status=PASS for the row being published.
*/

// ============================================================
// READ-ONLY QUEUE SCHEDULE INTEGRITY AUDIT
// Run auditFuroraQueueSchedules() manually from Apps Script.
// This function never edits queue rows or changes existing publish slots.
// Parser intentionally uses no regular expressions to avoid Apps Script
// slash-escaping / "Invalid regular expression flags" copy-paste failures.
// ============================================================

function parseFuroraQueueUtcSlot_(value) {
  if (value instanceof Date && !isNaN(value.getTime())) return value;

  var raw = String(value || "").trim();
  if (!raw) return null;
  if (raw.toUpperCase().slice(-3) === "UTC") {
    raw = raw.slice(0, -3).trim();
  }
  if (!raw) return null;

  var separator = raw.indexOf(" ");
  if (separator < 0) separator = raw.indexOf("T");
  if (separator < 0) return null;

  var datePart = raw.slice(0, separator);
  var timePart = raw.slice(separator + 1);
  var dateBits = datePart.split("-");
  var timeBits = timePart.split(":");
  if (dateBits.length !== 3 || timeBits.length < 2 || timeBits.length > 3) return null;

  var year = Number(dateBits[0]);
  var month = Number(dateBits[1]);
  var day = Number(dateBits[2]);
  var hour = Number(timeBits[0]);
  var minute = Number(timeBits[1]);
  var second = timeBits.length > 2 ? Number(timeBits[2]) : 0;
  var parts = [year, month, day, hour, minute, second];
  for (var p = 0; p < parts.length; p++) {
    if (!isFinite(parts[p])) return null;
  }
  if (dateBits[0].length !== 4 || dateBits[1].length !== 2 || dateBits[2].length !== 2) return null;
  if (timeBits[0].length !== 2 || timeBits[1].length !== 2) return null;
  if (timeBits.length > 2 && timeBits[2].length !== 2) return null;

  var parsed = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
  if (parsed.getUTCFullYear() !== year ||
      parsed.getUTCMonth() !== month - 1 ||
      parsed.getUTCDate() !== day ||
      parsed.getUTCHours() !== hour ||
      parsed.getUTCMinutes() !== minute ||
      parsed.getUTCSeconds() !== second) return null;
  return parsed;
}

function auditFuroraQueueSchedules() {
  var sheet = getQueueSheet_();
  var map = getQueueHeaderMap_(sheet);
  var required = ["Status", "Target Publish Slot (UTC)", "Video URL", "Compliance Status"];
  var missing = required.filter(function(header) { return !map[header]; });
  if (missing.length) throw new Error("Schedule audit cannot run; missing columns: " + missing.join(", "));

  var lastRow = sheet.getLastRow();
  var now = new Date();
  var findings = [];
  var slotRows = {};
  var scheduled = 0;
  var due = 0;
  var future = 0;
  var approved = 0;
  var published = 0;

  if (lastRow >= 2) {
    var rows = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn()).getValues();
    rows.forEach(function(row, index) {
      var rowNum = index + 2;
      var status = String(row[map["Status"] - 1] || "").trim().toUpperCase();
      if (status === "PUBLISHED") { published++; return; }
      if (status === "APPROVED") { approved++; return; }
      if (status !== "SCHEDULED" && status !== "FORCE_PUBLISH") return;

      scheduled++;
      var rawSlot = row[map["Target Publish Slot (UTC)"] - 1];
      var slot = parseFuroraQueueUtcSlot_(rawSlot);
      if (!slot) {
        findings.push("Row " + rowNum + ": missing/invalid UTC publish slot; left unchanged.");
      } else {
        var key = slot.toISOString();
        if (!slotRows[key]) slotRows[key] = [];
        slotRows[key].push(rowNum);
        if (slot.getTime() <= now.getTime()) due++; else future++;
      }

      var videoUrl = String(row[map["Video URL"] - 1] || "").trim().toLowerCase();
      if (videoUrl.indexOf("https://") !== 0) {
        findings.push("Row " + rowNum + ": Video URL is missing or not HTTPS.");
      }
      var compliance = String(row[map["Compliance Status"] - 1] || "").trim().toUpperCase();
      if (compliance !== "PASS") {
        findings.push("Row " + rowNum + ": Compliance Status is " + (compliance || "MISSING") + "; publisher must block it.");
      }
    });
  }

  Object.keys(slotRows).forEach(function(key) {
    if (slotRows[key].length > 1) {
      findings.push("Duplicate publish slot " + key + " used by rows " + slotRows[key].join(", ") + ".");
    }
  });

  var summary = [
    "Furora Haven Queue Schedule Audit (READ ONLY)",
    "Checked at: " + Utilities.formatDate(now, "UTC", "yyyy-MM-dd HH:mm:ss") + " UTC",
    "Scheduled/Force rows: " + scheduled,
    "Due now: " + due,
    "Future: " + future,
    "Approved awaiting scheduling: " + approved,
    "Published rows: " + published,
    "Findings: " + findings.length,
    findings.length ? findings.join("\n") : "No schedule integrity issues detected."
  ].join("\n");
  Logger.log(summary);
  sendFuroraMsg_(getFuroraProp_("TELEGRAM_CHAT_ID"), "<b>Queue Schedule Audit</b>\\n" +
    escHtml_(summary).substring(0, 3800));
  return { scheduled: scheduled, due: due, future: future, approved: approved, published: published, findings: findings };
}
