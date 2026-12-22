/**
 * name: Crop to Page / Artboard
 * description: Clips each selected object to the artboard that contains it, or to the page if it isn't on an artboard.
 * version: 1.0.0
 */
'use strict';

const { app } = require('/application');
const { Document } = require('/document');
const { DocumentCommand, AddChildNodesCommandBuilder, InsertionMode } = require('/commands');
const { ShapeNodeDefinition } = require('/nodes');
const { ShapeRectangle } = require('/shapes');
const { Rectangle } = require('/geometry');
const { Selection } = require('/selections');
const { FillDescriptor } = require('/fills');
const { NodeMoveType, NodeChildType } = require('affinity:dom');

const TITLE = 'Crop to Page / Artboard';

const validBox = b => b && [b.x, b.y, b.width, b.height].every(Number.isFinite) &&
    b.width > 0 && b.height > 0;

const isArtboard = n => !!n.artboardInterface?.isArtboardEnabled;

// Nearest artboard ancestor of the node, or null
function findArtboard(node) {
    let p = node.parent;
    while (p) {
        if (isArtboard(p)) return p;
        p = p.parent;
    }
    return null;
}

// Page area of a spread (no bleed), with fallbacks
function getPageBox(doc, spread) {
    const attempts = [
        () => spread.getSpreadExtents({ includeSpread: true, includeBleed: false, includeChildren: false }),
        () => spread.getSpreadExtents(true, false, false),
        () => spread.baseBox,
        () => spread.spreadBaseBox,
        () => ({ x: 0, y: 0, width: doc.widthPixels, height: doc.heightPixels })
    ];
    for (const get of attempts) {
        try {
            const b = get();
            if (validBox(b)) return b;
        } catch (e) { /* try next */ }
    }
    return null;
}

function cropToContainer(doc) {
    const originals = [];
    for (let i = 0; i < doc.selection.length; i++) {
        const n = doc.selection.at(i).node;
        if (n) originals.push(n);
    }
    if (!originals.length) throw new Error('Please select at least one object.');

    const select = n => Selection.create(doc, n);
    const results = [];
    const failures = [];

    for (const original of originals) {
        const name = original.userDescription || original.defaultDescription || 'Object';
        const start = doc.history.position;
        try {
            if (isArtboard(original)) throw new Error('This is an artboard itself.');

            const spread = original.spread;
            if (!spread.isSameNode(doc.currentSpread)) {
                doc.executeCommand(DocumentCommand.createSetCurrentSpread(spread));
            }

            // Target area: containing artboard first, otherwise the page
            const artboard = findArtboard(original);
            const box = artboard ? artboard.getSpreadBaseBox() : getPageBox(doc, spread);
            if (!validBox(box)) throw new Error('Could not read the page/artboard bounds.');

            // Rectangle with the exact size and position of the target, no fill/stroke
            const def = ShapeNodeDefinition.createDefault();
            def.shape = ShapeRectangle.create();
            def.setBoundingRectangle(new Rectangle(box.x, box.y, box.width, box.height));

            const builder = AddChildNodesCommandBuilder.create();
            builder.setInsertionTarget(spread);
            builder.setInsertionMode(InsertionMode.Inside_AtFront);
            builder.addNode(def);
            const cmd = builder.createCommand(true, NodeChildType.Main);
            doc.executeCommand(cmd);
            const mask = cmd.newNodes[0];
            if (!mask) throw new Error('Could not create the crop rectangle.');

            doc.executeCommand(DocumentCommand.createSetBrushFill(select(mask), FillDescriptor.createNone()));
            doc.executeCommand(DocumentCommand.createSetPenFill(select(mask), FillDescriptor.createNone()));
            mask.userDescription = 'Crop: ' + name;

            // Put the rectangle where the object is, then nest the object inside it (clips it)
            doc.executeCommand(DocumentCommand.createMoveNodes(
                select(mask), original, NodeMoveType.Before, NodeChildType.Main));
            doc.executeCommand(DocumentCommand.createMoveNodes(
                select(original), mask, NodeMoveType.Inside, NodeChildType.Main));
            if (!original.parent.isSameNode(mask)) throw new Error('Could not clip the object.');

            results.push(mask);
        } catch (error) {
            if (doc.history.position !== start) doc.history.position = start; // roll back this object only
            results.push(original);
            failures.push(name + ': ' + String(error.message || error));
        }
    }

    doc.selection = results;
    return failures;
}

function main() {
    try {
        const doc = Document.current;
        if (!doc) throw new Error('Please open a document first.');
        const failures = cropToContainer(doc);
        if (failures.length) app.alert(failures.join('\n'), TITLE);
    } catch (error) {
        app.alert(String(error.message || error), TITLE);
    }
}

main();