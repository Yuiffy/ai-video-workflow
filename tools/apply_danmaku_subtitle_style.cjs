'use strict';

// Reuse the maintained subtitle implementation without running ASR or an upload queue.
const fs = require('node:fs');
const path = require('node:path');
const [srtArg, assArg, widthArg, heightArg, repoArg] = process.argv.slice(2);
const width = Number(widthArg), height = Number(heightArg);
if (!srtArg || !assArg || !Number.isInteger(width) || width <= 0 || !Number.isInteger(height) || height <= 0) {
    console.error('Usage: node apply_danmaku_subtitle_style.cjs <reviewed.srt> <output.ass> <width> <height> [danmaku-ts-repo]');
    process.exit(2);
}
const repo = path.resolve(repoArg || 'D:/workspace/myrepo/danmaku-to-summary-ts');
const srt = path.resolve(srtArg), ass = path.resolve(assArg);
if (srt === ass) throw new Error('SRT input and ASS output must differ');
const configPath = ['production.json', 'default.json'].map(name => path.join(repo, 'config', name)).find(fs.existsSync);
if (!configPath) throw new Error('danmaku-ts config missing; provide the repository path');
const config = JSON.parse(fs.readFileSync(configPath, 'utf8').replace(/^\uFEFF/, ''));
if (!config.clipTopics) throw new Error('clipTopics missing; inspect the current repository config structure');
const subtitleConfig = Object.fromEntries(Object.entries(config.clipTopics).filter(([key]) => key.startsWith('subtitle')));
const { calculateSubtitleStyle } = require(path.join(repo, 'src/scripts/clipping/subtitle_encoding.js'));
const { writeTemporaryBurnAssFromSrt } = require(path.join(repo, 'src/scripts/topic_clipper.js'));
const style = calculateSubtitleStyle(width, height, subtitleConfig);
fs.mkdirSync(path.dirname(ass), { recursive: true });
writeTemporaryBurnAssFromSrt(srt, ass, style);
fs.writeFileSync(`${ass}.style.json`, JSON.stringify(style, null, 2) + '\n', 'utf8');
console.log(JSON.stringify({ ass, ...style }, null, 2));
