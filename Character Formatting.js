/*
 * Character Formatting.js
 * Affinity script (JSLib). Select a text frame (or text) then run.
 * Applies character formatting to the selected text range, or the whole frame.
 */
'use strict';

const { Dialog, DialogResult } = require('/dialog.js');
const { Document } = require('/document.js');
const { DocumentCommand } = require('/commands.js');
const { Selection, TextSelection } = require('/selections.js');
const {
    StoryDelta,
    GlyphAttDoubleType,
    GlyphAttStringType,
    CapsType,
    SuperSubType,
    UnderlineType,
    StrikeoutType
} = require('/storydelta.js');
const { Font } = require('/fonts.js');

function isOk(result) { return (result?.value ?? result) == DialogResult.Ok.value; }

function getDoc() {
    const app = require('/application.js');
    let doc = null;
    try { doc = Document.current || (Document.all && Document.all[0]); } catch (e) {}
    try { if (!doc && app.documents && app.documents.current) doc = app.documents.current; } catch (e) {}
    try { if (!doc && typeof app.activeDocument === 'function') doc = app.activeDocument(); } catch (e) {}
    return doc;
}

function getSelectedTextNodes(doc) {
    const nodes = (doc.selection && doc.selection.nodes) ? Array.from(doc.selection.nodes) : [];
    return nodes.filter(n => n && n.storyInterface && n.storyInterface.story);
}

function nodeId(n) {
    try { if (n && n.handle !== undefined && n.handle !== null) return String(n.handle); } catch (e) {}
    try { if (n && n.id !== undefined && n.id !== null) return String(n.id); } catch (e) {}
    return null;
}

function getRangesForNode(doc, node) {
    const ranges = [];
    try {
        const items = (doc.selection && doc.selection.items) ? Array.from(doc.selection.items) : [];
        const nid = nodeId(node);
        for (const item of items) {
            let itemNode = null;
            try { itemNode = item.node; } catch (e) {}
            const iid = nodeId(itemNode);
            if (nid && iid && nid !== iid) continue;
            const subs = (item && item.subSelections) ? item.subSelections : [];
            for (const sub of subs) {
                try {
                    if (sub && sub.ranges) {
                        for (const r of sub.ranges) {
                            const b = (r && typeof r.begin === 'number') ? r.begin : 0;
                            const e = (r && typeof r.end === 'number') ? r.end : b;
                            if (e > b) ranges.push({ begin: b, end: e });
                        }
                    } else if (sub && typeof sub.begin === 'number' && typeof sub.end === 'number' && sub.end > sub.begin) {
                        ranges.push({ begin: sub.begin, end: sub.end });
                    }
                } catch (e) {}
            }
        }
    } catch (e) {}
    return ranges;
}

function num(v, def) {
    const n = parseFloat(String(v).replace(',', '.').trim());
    return isFinite(n) ? n : def;
}

function toBool(v) {
    if (typeof v === 'boolean') return v;
    if (typeof v === 'number') return v !== 0;
    const s = String(v).trim().toLowerCase();
    return s === 'true' || s === '1' || s === 'yes' || s === 'on';
}

function safeName(fn, fallback) {
    try { const v = fn(); if (v !== undefined && v !== null) return String(v); } catch (e) {}
    return fallback;
}

function main() {
    const doc = getDoc();
    if (!doc) { console.log('No active document.'); return; }
    const textNodes = getSelectedTextNodes(doc);
    if (!textNodes.length) { console.log('Select a text frame first.'); return; }

    let dFont = '', dSize = 12, dTracking = 0, dBaseline = 0;
    let dBold = false, dItalic = false, dUnderline = false, dStrike = false;
    let dCaps = 0, dSuperSub = 0;
    try {
        const story = textNodes[0].storyInterface.story;
        const atts = story.getGlyphAtts(0);
        try { dFont = safeName(() => atts.font && (atts.font.postscriptName || atts.font.familyName), ''); } catch (e) {}
        try { dSize = Number(atts.height || 12); } catch (e) {}
        try { dTracking = Number(atts.characterSpacing || 0); } catch (e) {}
        try { dBaseline = Number(atts.baselineAdvance || 0); } catch (e) {}
        try { dBold = !!(atts.font && atts.font.isBold); } catch (e) {}
        try { dItalic = !!(atts.font && atts.font.isItalic); } catch (e) {}
        try { dUnderline = atts.underlineType && atts.underlineType.value !== UnderlineType.None.value; } catch (e) {}
        try { dStrike = atts.strikeoutType && atts.strikeoutType.value !== StrikeoutType.None.value; } catch (e) {}
        try { dCaps = atts.capsType ? atts.capsType.value : 0; } catch (e) {}
        try { dSuperSub = atts.superSubType ? atts.superSubType.value : 0; } catch (e) {}
    } catch (e) {}

    const dlg = Dialog.create('Character Formatting');
    const col = dlg.addColumn();
    const g = col.addGroup('Character');
    dlg.font = g.addTextBox('Font PostScript name (optional)', dFont);
    dlg.size = g.addTextBox('Font size (pt)', String(dSize));
    dlg.tracking = g.addTextBox('Tracking / character spacing', String(dTracking));
    dlg.baseline = g.addTextBox('Baseline shift', String(dBaseline));
    dlg.bold = g.addSwitch('Bold', dBold);
    dlg.italic = g.addSwitch('Italic', dItalic);
    dlg.underline = g.addSwitch('Underline', dUnderline);
    dlg.strike = g.addSwitch('Strikethrough', dStrike);
    dlg.caps = g.addComboBox('Caps', ['Normal', 'All Caps', 'Small Caps', 'All Small Caps', 'Title Case'], Math.min(Math.max(Number(dCaps) || 0, 0), 4));
    dlg.supersub = g.addComboBox('Position', ['Normal', 'Superscript', 'Subscript'], Math.min(Math.max(Number(dSuperSub) || 0, 0), 2));
    col.addStaticText('', 'Applies to selected text; if none, to the whole frame. Leave font blank to keep current font.');
    if (!isOk(dlg.runModal())) return;

    const fontName = String(dlg.font.text || '').trim();
    const size = num(dlg.size.text, dSize);
    const tracking = num(dlg.tracking.text, dTracking);
    const baseline = num(dlg.baseline.text, dBaseline);
    const bold = toBool(dlg.bold.value);
    const italic = toBool(dlg.italic.value);
    const underline = toBool(dlg.underline.value);
    const strike = toBool(dlg.strike.value);
    const capsIdx = Math.min(Math.max(dlg.caps.selectedIndex || 0, 0), 4);
    const superSubIdx = Math.min(Math.max(dlg.supersub.selectedIndex || 0, 0), 2);
    const capsMap = [CapsType.None, CapsType.All, CapsType.Small, CapsType.AllSmall, CapsType.Title];
    const superSubMap = [SuperSubType.None, SuperSubType.Superscript, SuperSubType.Subscript];

    const deltas = [];
    deltas.push(StoryDelta.createGlyphDouble(GlyphAttDoubleType.Height, size));
    deltas.push(StoryDelta.createGlyphDouble(GlyphAttDoubleType.CharacterSpacing, tracking));
    deltas.push(StoryDelta.createGlyphDouble(GlyphAttDoubleType.BaselineAdvance, baseline));
    if (fontName) {
        try { deltas.push(StoryDelta.createFont(new Font(fontName))); } catch (e) { console.log('Font not applied: ' + String(e && e.message ? e.message : e)); }
    }
    // Bold/italic best-effort via font variant fields when possible is complex across fonts;
    // apply simple style flags through available delta creators only when present.
    try { if (typeof StoryDelta.createBold === 'function') deltas.push(StoryDelta.createBold(bold)); } catch (e) {}
    try { if (typeof StoryDelta.createItalic === 'function') deltas.push(StoryDelta.createItalic(italic)); } catch (e) {}
    deltas.push(StoryDelta.createUnderlineType(underline ? UnderlineType.Single : UnderlineType.None));
    deltas.push(StoryDelta.createStrikeoutType(strike ? StrikeoutType.Single : StrikeoutType.None));
    deltas.push(StoryDelta.createCapsType(capsMap[capsIdx]));
    deltas.push(StoryDelta.createSuperSubType(superSubMap[superSubIdx]));

    const delta = StoryDelta.createComposite(deltas);

    for (const node of textNodes) {
        const story = node.storyInterface.story;
        const length = (story && typeof story.length === 'number') ? story.length : 0;
        if (length <= 0) continue;
        let ranges = getRangesForNode(doc, node);
        if (!ranges.length) ranges = [{ begin: 0, end: length }];
        const sel = Selection.create(doc);
        try { sel.addNode(node); } catch (e) { try { sel.addNodes([node]); } catch (e2) {} }
        let added = false;
        try { sel.addSubSelection(node, TextSelection.create(ranges)); added = true; } catch (e) {}
        if (!added) {
            try { sel.addSubSelectionForNode(node, TextSelection.create(ranges)); added = true; } catch (e) {}
        }
        if (!added) {
            try { sel.addSubSelection(node, TextSelection.create([{ begin: 0, end: length }])); } catch (e) {}
        }
        doc.executeCommand(DocumentCommand.createFormatText(sel, delta));
    }
    console.log('Character formatting applied.');
}

main();
