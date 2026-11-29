// Time Library client: the menu bar icon on macOS (JavaScript for Automation; nothing to install).
//   osascript -l JavaScript icon_mac.js <client home> [--once | --glyph <png> <scale>]
// It reads status.json (written by the client) and asks for things by leaving files
// the client looks for: paused, verify-now, icon-off. --once prints what it would show;
// --glyph draws the icon into a picture (to look at it).
// The icon is a template image, as menu bar icons are: one colour, which macOS turns white
// or black to suit the menu bar. A library front with a clock in its gable.
ObjC.import('Cocoa');

const STALE_AFTER = 15 * 60;

function say(text) {
  $.NSFileHandle.fileHandleWithStandardError.writeData($(`${text}\n`).dataUsingEncoding($.NSUTF8StringEncoding));
}

function chinese() {
  try {
    const first = $.NSLocale.preferredLanguages.firstObject;
    return !first.isNil() && /^zh/i.test(first.js);
  } catch (error) {
    return false;
  }
}

const ZH = chinese();
const T = ZH ? {
  name: '忆凡尘', starting: '正在启动…', ok: '已连上 · 今天传了 {0} 句', paused: '采集已暂停(查记忆照常)',
  unreachable: '连不上服务端,恢复后接着传,不会丢', revoked: '这台电脑已被服务端吊销', refused: '服务端拒绝了:{0}',
  stale: '客户端没在运行', pending: '还有 {0} 句待传', checking: '正在核对有没有漏收…', checkedNone: '{0}核对过:没有漏收',
  checkedSent: '{0}核对过:补传了 {1} 句', checkedHeld: '{0}核对过:{1} 句太多没自动补(tl.py verify --repair)',
  open: '打开后台', pause: '暂停采集', resume: '继续采集', verify: '立即核对漏收', log: '打开日志',
  close: '关闭图标(采集照常,下次登录再出现)', now: '刚刚', minutes: '{0} 分钟前', hours: '{0} 小时前', days: '{0} 天前',
} : {
  name: 'Time Library', starting: 'Starting…', ok: 'Connected · {0} turns sent today', paused: 'Collecting paused (recall still works)',
  unreachable: 'Server unreachable; nothing is lost, it carries on later', revoked: 'This computer was revoked on the server',
  refused: 'The server refused: {0}', stale: 'The client is not running', pending: '{0} turns still to send',
  checking: 'Checking for missed turns…', checkedNone: 'Checked {0}: nothing missed', checkedSent: 'Checked {0}: sent {1} missed turns',
  checkedHeld: 'Checked {0}: {1} turns held back (tl.py verify --repair)',
  open: 'Open the admin page', pause: 'Pause collecting', resume: 'Resume collecting', verify: 'Check for missed turns now',
  log: 'Open the log', close: 'Close the icon (collecting goes on; back at next login)', now: 'just now', minutes: '{0} min ago',
  hours: '{0} h ago', days: '{0} d ago',
};

function fill(text, ...args) {
  return text.replace(/\{(\d+)\}/g, (slot, n) => String(args[Number(n)]));
}

function number(n) {
  return Number(n || 0).toLocaleString(ZH ? 'zh-CN' : 'en-US');
}

function ago(seconds) {
  if (seconds < 90) return T.now;
  if (seconds < 3600) return fill(T.minutes, Math.round(seconds / 60));
  if (seconds < 86400) return fill(T.hours, Math.round(seconds / 3600));
  return fill(T.days, Math.round(seconds / 86400));
}

function exists(path) {
  return $.NSFileManager.defaultManager.fileExistsAtPath($(path));
}

function readJson(path) {
  try {
    const text = $.NSString.stringWithContentsOfFileEncodingError($(path), $.NSUTF8StringEncoding, null);
    return text.isNil() ? {} : JSON.parse(text.js);
  } catch (error) {
    return {};
  }
}

function touch(path, text) {
  $(text || '').writeToFileAtomicallyEncodingError($(path), true, $.NSUTF8StringEncoding, null);
}

function remove(path) {
  $.NSFileManager.defaultManager.removeItemAtPathError($(path), null);
}

// What the menu shows, from the files alone.
function look(home, now) {
  const s = readJson(`${home}/status.json`);
  const paused = exists(`${home}/paused`);
  const asked = exists(`${home}/verify-now`);
  let state = s.state || 'starting';
  if (!s.at || now - s.at > STALE_AFTER) state = 'stale';
  else if (paused) state = 'paused';
  const lines = [];
  if (state === 'ok') lines.push(fill(T.ok, number(s.sent_today)));
  else if (state === 'refused') lines.push(fill(T.refused, s.problem || ''));
  else lines.push(T[state] || T.starting);
  if (state === 'ok' && s.pending) lines.push(fill(T.pending, number(s.pending)));
  if (asked && state === 'ok') lines.push(T.checking);
  else if (s.verify && s.verify.at) {
    const when = ago(now - s.verify.at);
    if (s.verify.held_back) lines.push(fill(T.checkedHeld, when, number(s.verify.held_back)));
    else if (s.verify.repaired) lines.push(fill(T.checkedSent, when, number(s.verify.repaired)));
    else lines.push(fill(T.checkedNone, when));
  }
  return {
    state,
    lines,
    paused,
    can_verify: state === 'ok' && !asked,
    tint: state === 'ok' || state === 'starting' ? '' : state === 'paused' ? 'grey' : 'orange',
    server: s.server || '',
    log: s.log || `${home}/client.log`,
    device: s.device || '',
  };
}

// The library front with a clock in its gable, in an 18-point square (y up). Template unless coloured.
function glyph(scale, colour) {
  const side = 18 * scale;
  const image = $.NSImage.alloc.initWithSize($.NSMakeSize(side, side));
  image.lockFocus;
  const turn = $.NSAffineTransform.transform;
  turn.scaleBy(scale);
  turn.concat;
  (colour || $.NSColor.blackColor).setFill;
  const roof = $.NSBezierPath.bezierPath;
  roof.moveToPoint($.NSMakePoint(1.2, 11.6));
  roof.lineToPoint($.NSMakePoint(16.8, 11.6));
  roof.lineToPoint($.NSMakePoint(9, 17));
  roof.closePath;
  roof.fill;
  $.NSBezierPath.fillRect($.NSMakeRect(2.2, 10.2, 13.6, 1.0));
  [3.1, 6.5, 9.8, 13.2].forEach((x) => $.NSBezierPath.fillRect($.NSMakeRect(x, 4.3, 1.7, 5.9)));
  $.NSBezierPath.fillRect($.NSMakeRect(2, 2.9, 14, 1.2));
  $.NSBezierPath.fillRect($.NSMakeRect(1, 1, 16, 1.3));
  // The clock: a round hole in the gable, with its hands left standing.
  $.NSGraphicsContext.currentContext.setCompositingOperation($.NSCompositingOperationClear);
  $.NSBezierPath.bezierPathWithOvalInRect($.NSMakeRect(7.15, 11.95, 3.7, 3.7)).fill;
  $.NSGraphicsContext.currentContext.setCompositingOperation($.NSCompositingOperationSourceOver);
  $.NSBezierPath.fillRect($.NSMakeRect(8.7, 13.75, 0.6, 1.5));
  $.NSBezierPath.fillRect($.NSMakeRect(8.7, 13.5, 1.3, 0.55));
  image.unlockFocus;
  image.setTemplate(!colour);
  return image;
}

function run(argv) {
  const home = argv[0];
  if (argv.indexOf('--once') !== -1) return JSON.stringify(look(home, Date.now() / 1000));
  const asked = argv.indexOf('--glyph');
  if (asked !== -1) {
    const image = glyph(Number(argv[asked + 2] || 8), null);
    const bitmap = $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation);
    bitmap.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({})).writeToFileAtomically($(argv[asked + 1]), true);
    return '';
  }

  const app = $.NSApplication.sharedApplication;
  app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
  touch(`${home}/icon.pid`, `${$.NSProcessInfo.processInfo.processIdentifier}\n`);

  const plain = glyph(1, null);
  const warning = glyph(1, $.NSColor.systemOrangeColor);

  const item = $.NSStatusBar.systemStatusBar.statusItemWithLength($.NSVariableStatusItemLength);
  const menu = $.NSMenu.alloc.init;
  menu.setAutoenablesItems(false);
  let current = look(home, Date.now() / 1000);
  let shownTint = null;

  ObjC.registerSubclass({
    name: 'TimeLibraryIconTarget',
    protocols: ['NSMenuDelegate'],
    methods: {
      'tick:': { types: ['void', ['id']], implementation: () => refresh() },
      'menuWillOpen:': { types: ['void', ['id']], implementation: () => refresh() },
      'openAdmin:': {
        types: ['void', ['id']],
        implementation: () => { if (current.server) $.NSWorkspace.sharedWorkspace.openURL($.NSURL.URLWithString($(`${current.server}/`))); },
      },
      'togglePause:': {
        types: ['void', ['id']],
        implementation: () => {
          if (exists(`${home}/paused`)) remove(`${home}/paused`);
          else touch(`${home}/paused`, `${new Date().toISOString()}\n`);
          refresh();
        },
      },
      'verifyNow:': { types: ['void', ['id']], implementation: () => { touch(`${home}/verify-now`, ''); refresh(); } },
      'openLog:': { types: ['void', ['id']], implementation: () => $.NSWorkspace.sharedWorkspace.openURL($.NSURL.fileURLWithPath($(current.log))) },
      'closeIcon:': {
        types: ['void', ['id']],
        implementation: () => {
          touch(`${home}/icon-off`, '');
          remove(`${home}/icon.pid`);
          app.terminate(null);
        },
      },
    },
  });
  const target = $.TimeLibraryIconTarget.alloc.init;
  menu.setDelegate(target);

  function entry(title, action) {
    const made = $.NSMenuItem.alloc.initWithTitleActionKeyEquivalent($(title), action, $(''));
    if (action) made.setTarget(target);
    else made.setEnabled(false);
    return made;
  }

  const header = entry(T.name, null);
  const lineItems = [entry('', null), entry('', null), entry('', null)];
  const openItem = entry(T.open, 'openAdmin:');
  const pauseItem = entry(T.pause, 'togglePause:');
  const verifyItem = entry(T.verify, 'verifyNow:');
  const logItem = entry(T.log, 'openLog:');
  const closeItem = entry(T.close, 'closeIcon:');
  menu.addItem(header);
  lineItems.forEach((line) => menu.addItem(line));
  menu.addItem($.NSMenuItem.separatorItem);
  [openItem, pauseItem, verifyItem, logItem].forEach((made) => menu.addItem(made));
  menu.addItem($.NSMenuItem.separatorItem);
  menu.addItem(closeItem);
  item.setMenu(menu);

  function refresh() {
    try {
      current = look(home, Date.now() / 1000);
      header.setTitle($(current.device ? `${T.name} · ${current.device}` : T.name));
      lineItems.forEach((line, index) => {
        line.setTitle($(current.lines[index] || ''));
        line.setHidden(!current.lines[index]);
      });
      pauseItem.setTitle($(current.paused ? T.resume : T.pause));
      verifyItem.setEnabled(current.can_verify);
      openItem.setEnabled(Boolean(current.server));
      item.button.setToolTip($(`${T.name} · ${current.lines[0]}`));
      if (shownTint !== current.tint) {
        // Something wrong: orange. Paused: dimmed, as the menu bar dims what is off.
        item.button.setImage(current.tint === 'orange' ? warning : plain);
        item.button.setAppearsDisabled(current.tint === 'grey');
        shownTint = current.tint;
      }
    } catch (error) {
      say(`icon refresh: ${error}`);
    }
  }

  refresh();
  $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(5, target, 'tick:', null, true);
  app.run;
  return '';
}
