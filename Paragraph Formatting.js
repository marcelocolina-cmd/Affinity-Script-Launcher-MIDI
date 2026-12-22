/*
 * Paragraph Formatting.js
 * Affinity script (JSLib). Select a text frame (or text) then run.
 * Applies paragraph formatting to the selected text range, or the whole frame.
 */
'use strict';

const { Dialog, DialogResult } = require('/dialog.js');
const { Document } = require('/document.js');
const { DocumentCommand } = require('/commands.js');
const { Selection, TextSelection } = require('/selections.js');
const {
    StoryDelta,
    ParagraphAlignXType,
    ParagraphLeadingType,
    ParagraphAttDoubleType
} = require('/storydelta.js');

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

function main() {
    const doc = getDoc();
    if (!doc) { console.log('No active document.'); return; }
    const textNodes = getSelectedTextNodes(doc);
    if (!textNodes.length) { console.log('Select a text frame first.'); return; }

    // Defaults from first paragraph of first selected text node.
    let dAlign = 0, dLeft = 0, dFirst = 0, dRight = 0, dBefore = 0, dAfter = 0, dLeading = 12;
    try {
        const story = textNodes[0].storyInterface.story;
        const atts = story.getParagraphAtts(0);
        try { dAlign = atts.alignXType ? atts.alignXType.value : 0; } catch (e) {}
        try { dLeft = Number(atts.leftIndent || 0); } catch (e) {}
        try { dFirst = Number(atts.firstLineIndent || 0); } catch (e) {}
        try { dRight = Number(atts.rightIndent || 0); } catch (e) {}
        try { dBefore = Number(atts.spaceBefore || 0); } catch (e) {}
        try { dAfter = Number(atts.spaceAfter || 0); } catch (e) {}
        try {
            if (atts.leadingType && atts.leadingType.value === ParagraphLeadingType.Absolute.value && atts.absoluteLeading) {
                dLeading = Number(atts.absoluteLeading);
            } else if (atts.absoluteLeading) {
                dLeading = Number(atts.absoluteLeading);
            } else if (atts.relativeLeading) {
                dLeading = Number(atts.relativeLeading) * 12;
            }
        } catch (e) {}
    } catch (e) {}

    const dlg = Dialog.create('Paragraph Formatting');
    const col = dlg.addColumn();
    const g = col.addGroup('Paragraph');
    dlg.align = g.addComboBox('Alignment', ['Left', 'Center', 'Right', 'Justify', 'Justify Left', 'Justify Center', 'Justify Right', 'Justify All'], Math.min(Math.max(Number(dAlign) || 0, 0), 7));
    dlg.left = g.addTextBox('Left indent (pt)', String(dLeft));
    dlg.first = g.addTextBox('First line indent (pt)', String(dFirst));
    dlg.right = g.addTextBox('Right indent (pt)', String(dRight));
    dlg.before = g.addTextBox('Space before (pt)', String(dBefore));
    dlg.after = g.addTextBox('Space after (pt)', String(dAfter));
    dlg.leading = g.addTextBox('Leading (pt, absolute)', String(dLeading));
    col.addStaticText('', 'Applies to selected text; if none, to the whole frame.');
    if (!isOk(dlg.runModal())) return;

    const alignMap = [
        ParagraphAlignXType.Left,
        ParagraphAlignXType.Centre,
        ParagraphAlignXType.Right,
        ParagraphAlignXType.Justify,
        ParagraphAlignXType.JustifyLeft,
        ParagraphAlignXType.JustifyCentre,
        ParagraphAlignXType.JustifyRight,
        ParagraphAlignXType.JustifyAll
    ];
    const alignIdx = Math.min(Math.max(dlg.align.selectedIndex || 0, 0), alignMap.length - 1);
    const left = num(dlg.left.text, dLeft);
    const first = num(dlg.first.text, dFirst);
    const right = num(dlg.right.text, dRight);
    const before = num(dlg.before.text, dBefore);
    const after = num(dlg.after.text, dAfter);
    const leading = num(dlg.leading.text, dLeading);

    const delta = StoryDelta.createComposite([
        StoryDelta.createAlignX(alignMap[alignIdx]),
        StoryDelta.createLeftIndent(left),
        StoryDelta.createParagraphDouble(ParagraphAttDoubleType.FirstLineIndent, first),
        StoryDelta.createRightIndent(right),
        StoryDelta.createParagraphDouble(ParagraphAttDoubleType.SpaceBefore, before),
        StoryDelta.createParagraphDouble(ParagraphAttDoubleType.SpaceAfter, after),
        StoryDelta.createLeadingType(ParagraphLeadingType.Absolute),
        StoryDelta.createParagraphDouble(ParagraphAttDoubleType.AbsoluteLeading, leading)
    ]);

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
    console.log('Paragraph formatting applied.');
}

main();
