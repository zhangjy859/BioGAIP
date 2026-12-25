const fs = require('fs');
const path = require('path');

const KEEP_LOCALES = new Set(['en-US.pak', 'zh-CN.pak']);

/**
 * @electron/packager afterCopy hook that removes unused Chromium locale packs
 * from the packaged app directory, saving ~28 MB on Windows and Linux.
 */
module.exports = function pruneLocales(buildPath, _electronVersion, platform, _arch, callback) {
  try {
    if (platform === 'darwin') {
      return callback();
    }
    const localesDir = path.resolve(buildPath, '..', '..', 'locales');
    if (fs.existsSync(localesDir)) {
      let removed = 0;
      for (const entry of fs.readdirSync(localesDir)) {
        if (entry.endsWith('.pak') && !KEEP_LOCALES.has(entry)) {
          fs.unlinkSync(path.join(localesDir, entry));
          removed += 1;
        }
      }
      if (removed > 0) {
        console.log(`prune-locales: removed ${removed} unused locale pack(s) from ${localesDir}`);
      }
    }
    callback();
  } catch (err) {
    callback(err);
  }
};
