const Clutter = imports.gi.Clutter;
const GObject = imports.gi.GObject;
const St = imports.gi.St;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;

const ExtensionUtils = imports.misc.extensionUtils;
const Me = ExtensionUtils.getCurrentExtension();
const Main = imports.ui.main;
const Mainloop = imports.mainloop;
const PanelMenu = imports.ui.panelMenu;
const PopupMenu = imports.ui.popupMenu;

const FALLBACK_LOCK = '/usr/share/42/ft_lock';
let debounceTimeout = null;
let idleTimeout = null;

function _findPimpMyLockBin() {
    let customBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'pimp_my_lock']);
    if (GLib.file_test(customBin, GLib.FileTest.IS_EXECUTABLE)) {
        return customBin;
    }
    let legacyWrapper = GLib.build_filenamev([GLib.get_home_dir(), 'pimp_my_lock_wrapper.sh']);
    if (GLib.file_test(legacyWrapper, GLib.FileTest.IS_EXECUTABLE)) {
        return legacyWrapper;
    }
    return null;
}

function _spawnAsync(argv, fallbackToFtLock) {
    try {
        let proc = Gio.Subprocess.new(argv, 0);
        proc.wait_async(null, null);
    } catch (err) {
        logError(err, `[pimp_my_lock] failed to run ${argv.join(' ')}`);
        if (fallbackToFtLock) {
            try {
                let fallback = Gio.Subprocess.new([FALLBACK_LOCK], 0);
                fallback.wait_async(null, null);
            } catch (err2) {
                logError(err2, `[pimp_my_lock] fallback ${FALLBACK_LOCK} failed`);
            }
        }
    }
}

function _lockNow() {
    if (debounceTimeout !== null) {
        return;
    }
    debounceTimeout = Mainloop.timeout_add(420, function() {
        debounceTimeout = null;
        let bin = _findPimpMyLockBin();
        if (bin !== null) {
            _spawnAsync([bin], true);
        } else {
            _spawnAsync([FALLBACK_LOCK], false);
        }
        return false;
    });
}

function _runTool(args) {
    let bin = _findPimpMyLockBin();
    if (bin !== null) {
        _spawnAsync([bin].concat(args), false);
    }
}

function _startIdleScreen() {
    if (idleTimeout !== null) {
        return;
    }
    idleTimeout = Mainloop.timeout_add(150, function() {
        idleTimeout = null;
        _runTool(['--idle']);
        return false;
    });
}

function _openConfigFile() {
    let configPath = GLib.build_filenamev([
        GLib.get_user_config_dir(),
        'pimp_my_lock',
        'config.ini',
    ]);
    _runTool(['--init-config']);
    _spawnAsync(['xdg-open', configPath], false);
}

const LockIndicator = GObject.registerClass(
class LockIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.0, `${Me.metadata.name} Indicator`, false);

        let icon = new St.Icon({
            gicon: new Gio.ThemedIcon({name: 'system-lock-screen-symbolic'}),
            style_class: 'system-status-icon',
        });
        this.add_child(icon);

        let lockItem = new PopupMenu.PopupMenuItem('Lock Screen');
        lockItem.connect('activate', () => _lockNow());
        this.menu.addMenuItem(lockItem);

        let previewItem = new PopupMenu.PopupMenuItem('Preview Lockscreen');
        previewItem.connect('activate', () => _runTool(['--preview']));
        this.menu.addMenuItem(previewItem);

        let idleItem = new PopupMenu.PopupMenuItem('Idle Screen (Ctrl+C to exit)');
        idleItem.connect('activate', () => {
            this.menu.close(false);
            _startIdleScreen();
        });
        this.menu.addMenuItem(idleItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        let settingsItem = new PopupMenu.PopupMenuItem('Settings...');
        settingsItem.connect('activate', () => _runTool(['--gui']));
        this.menu.addMenuItem(settingsItem);

        let configItem = new PopupMenu.PopupMenuItem('Open config.ini');
        configItem.connect('activate', () => _openConfigFile());
        this.menu.addMenuItem(configItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        let plainLockItem = new PopupMenu.PopupMenuItem('Plain ft_lock (no overlay)');
        plainLockItem.connect('activate', () => _spawnAsync([FALLBACK_LOCK], false));
        this.menu.addMenuItem(plainLockItem);
    }

    vfunc_event(event) {
        if (event.type() === Clutter.EventType.BUTTON_PRESS) {
            let button = event.get_button();
            if (button === 1) {
                this.menu.close(false);
                _lockNow();
                return Clutter.EVENT_STOP;
            }
            if (button === 2) {
                this.menu.close(false);
                _runTool(['--preview']);
                return Clutter.EVENT_STOP;
            }
            if (button === 3) {
                this.menu.toggle();
                return Clutter.EVENT_STOP;
            }
        }
        if (event.type() === Clutter.EventType.TOUCH_BEGIN) {
            this.menu.toggle();
            return Clutter.EVENT_STOP;
        }
        return super.vfunc_event(event);
    }
});

class Extension {
    constructor() {
        this._indicator = null;
    }

    enable() {
        log(`enabling ${Me.metadata.name}`);
        this._indicator = new LockIndicator();
        Main.panel.addToStatusArea(`${Me.metadata.name} Indicator`, this._indicator);
    }

    disable() {
        log(`disabling ${Me.metadata.name}`);
        if (debounceTimeout !== null) {
            Mainloop.source_remove(debounceTimeout);
            debounceTimeout = null;
        }
        if (idleTimeout !== null) {
            Mainloop.source_remove(idleTimeout);
            idleTimeout = null;
        }
        if (this._indicator !== null) {
            this._indicator.destroy();
            this._indicator = null;
        }
    }
}

function init() {
    log(`initializing ${Me.metadata.name}`);
    return new Extension();
}
