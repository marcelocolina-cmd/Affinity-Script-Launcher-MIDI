/*
 * fit-text-to-frame.js
 *
 * Affinity scripting script (JavaScript SDK / JSLib).
 *
 * Enlarges the text inside the selected Frame Text object as much as possible
 * without overflowing the frame. Existing relative font-size differences are
 * preserved because every glyph-size run is scaled by the same factor.
 *
 * Select one Frame Text object containing text, then run this script.
 * Affinity runs top-level script code, so main() is called at the bottom.
 */

'use strict';

const { CompoundCommandBuilder, DocumentCommand } = require('/commands.js');
const { Document } = require('/document.js');
const { GlyphAttDoubleType } = require('/glyphatts.js');
const { Selection, TextSelection } = require('/selections.js');
const { OverflowPosition, TextFlowOverflowState } = require('/textflow.js');
const { StoryDelta } = require('/storydelta.js');

const MIN_PT = 0.1;
const MAX_PT = 144;
const ITERATIONS = 14;

function enumValue(value) {
    return value && value.value !== undefined ? value.value : value;
}

function errorText(e) {
    if (!e)
        return 'unknown error';
    return (e.name ? e.name + ': ' : '') +
        (e.message || String(e)) +
        (e.errorCode !== undefined ? ' [errorCode=' + e.errorCode + ']' : '');
}

function selectRange(doc, node, begin, end) {
    const sel = Selection.create(doc, node);
    sel.addSubSelectionForNode(node, TextSelection.create([{ begin: begin, end: end }]));
    return sel;
}

function readGlyphRuns(frame, pxPerPt) {
    const runs = [];

    for (const run of frame.story.glyphAttRuns) {
        const heightPx = run.glyphAtts.height;
        if (!(heightPx > 0) || !Number.isFinite(heightPx))
            continue;
        if (!(run.end > run.begin))
            continue;

        runs.push({
            begin: run.begin,
            end: run.end,
            baseHeightPx: heightPx,
            basePt: heightPx / pxPerPt
        });
    }

    return runs;
}

function applyFactor(doc, frame, runs, factor) {
    const builder = CompoundCommandBuilder.create();

    for (const run of runs) {
        const delta = StoryDelta.createGlyphDouble(
            GlyphAttDoubleType.Height,
            run.baseHeightPx * factor);

        builder.addCommand(
            DocumentCommand.createFormatText(
                selectRange(doc, frame, run.begin, run.end),
                delta));
    }

    doc.executeCommand(builder.createCommand());
}

function overflowStatus(frame) {
    const info = frame.textFrameInterface.textFlow.getOverflowInfo();
    const state = enumValue(info.state);
    const position = info.position;

    // No overflow position means the text fits. "Warn" with a position means
    // the text is at/over the overflow point.
    const fits = position === OverflowPosition.None &&
        state !== enumValue(TextFlowOverflowState.Warn);

    return {
        fits: fits,
        state: state,
        position: position
    };
}

function findFrame(doc) {
    const sel = doc.selection;
    if (!sel || !sel.length)
        return null;

    for (const item of sel.items) {
        const node = item.node;
        if (!node || !node.isFrameTextNode)
            continue;
        if (!node.story || node.story.isEmpty)
            continue;
        return node;
    }

    return null;
}

function autoFit(doc, frame) {
    const pxPerPt = doc.dpi / 72;
    const runs = readGlyphRuns(frame, pxPerPt);

    if (!runs.length)
        throw new Error('the selected frame has no usable glyph sizes');

    const baseMaxPt = Math.max(...runs.map(run => run.basePt));
    if (!(baseMaxPt > 0))
        throw new Error('the selected frame has an invalid font size');

    const maxPt = Math.max(MAX_PT, baseMaxPt * 2);
    let lowPt = MIN_PT;
    let highPt = Math.max(baseMaxPt, MIN_PT);
    let bestFitPt = null;

    const testSize = pt => {
        applyFactor(doc, frame, runs, pt / baseMaxPt);
        return overflowStatus(frame);
    };

    const restore = () => {
        if (runs.length)
            applyFactor(doc, frame, runs, 1);
    };

    console.log('step: base largest size ' + baseMaxPt.toFixed(3) + 'pt');

    try {
        // Confirm that a very small size fits before searching.
        let status = testSize(lowPt);
        console.log('step: lower bound ' + lowPt.toFixed(3) + 'pt -> ' +
            JSON.stringify(status));

        if (!status.fits)
            throw new Error('even ' + MIN_PT + 'pt overflows this frame');

        bestFitPt = lowPt;

        // Test the original size, then grow until overflow is found or capped.
        status = testSize(highPt);
        console.log('step: upper bound ' + highPt.toFixed(3) + 'pt -> ' +
            JSON.stringify(status));

        if (status.fits) {
            bestFitPt = highPt;

            while (status.fits && highPt < maxPt) {
                highPt = Math.min(maxPt, highPt * 2);
                status = testSize(highPt);
                console.log('step: raised upper bound ' + highPt.toFixed(3) + 'pt -> ' +
                    JSON.stringify(status));

                if (status.fits)
                    bestFitPt = highPt;
            }
        }

        if (status.fits) {
            console.log('WARN: no overflow found even at ' + maxPt.toFixed(3) + 'pt');
            console.log('Fitted text to ' + bestFitPt.toFixed(3) + 'pt.');
            return;
        }

        // lowPt fits, highPt overflows: find the largest fitting size.
        for (let i = 0; i < ITERATIONS; i++) {
            const midPt = (lowPt + highPt) / 2;
            status = testSize(midPt);

            console.log('step: trial ' + (i + 1) + ' ' + midPt.toFixed(3) + 'pt -> ' +
                (status.fits ? 'fits' : 'overflow'));

            if (status.fits) {
                lowPt = midPt;
                bestFitPt = midPt;
            }
            else {
                highPt = midPt;
            }
        }

        // Re-apply the best fitting size and verify it.
        applyFactor(doc, frame, runs, bestFitPt / baseMaxPt);
        const finalStatus = overflowStatus(frame);
        console.log('step: final ' + bestFitPt.toFixed(3) + 'pt -> ' +
            JSON.stringify(finalStatus));

        if (!finalStatus.fits)
            throw new Error('the final fitted size still overflows; original size restored');

        console.log('Fitted text to ' + bestFitPt.toFixed(3) + 'pt.');
    }
    catch (e) {
        try {
            restore();
        }
        catch (restoreError) {
            console.log('WARN: could not restore original size: ' + errorText(restoreError));
        }
        throw e;
    }
}

function main() {
    console.log('fit-text-to-frame: running');

    try {
        const doc = Document.current;
        if (!doc) {
            console.log('ERROR: no open document');
            return;
        }

        const frame = findFrame(doc);
        if (!frame) {
            console.log('ERROR: select a Frame Text object containing text');
            return;
        }

        autoFit(doc, frame);
    }
    catch (e) {
        console.log('ERROR: ' + errorText(e));
    }
}

main();
