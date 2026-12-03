const St = imports.gi.St;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;

const ExtensionUtils = imports.misc.extensionUtils;
const Me = ExtensionUtils.getCurrentExtension();
const Main = imports.ui.main;
const Mainloop = imports.mainloop;
const PanelMenu = imports.ui.panelMenu;

const FALLBACK_LOCK = '/usr/share/42/ft_lock';
let debounceTimeout = null;

class Extension {
    constructor() {
        this._indicator = null;
    }

    enable() {
        log(`enabling ${Me.metadata.name}`);

        let indicatorName = `${Me.metadata.name} Indicator`;
        this._indicator = new PanelMenu.Button(0.0, indicatorName, false);

        let icon = new St.Icon({
            gicon: new Gio.ThemedIcon({name: 'system-lock-screen-symbolic'}),
            style_class: 'system-status-icon',
        });
        this._indicator.add_child(icon);
        this._indicator.connect('button-press-event', _lock);

        Main.panel.addToStatusArea(indicatorName, this._indicator);
    }

    disable() {
        log(`disabling ${Me.metadata.name}`);

        if (debounceTimeout !== null) {
            Mainloop.source_remove(debounceTimeout);
            debounceTimeout = null;
        }
        if (this._indicator !== null) {
            this._indicator.destroy();
            this._indicator = null;
        }
    }
}

function _resolveLockCommand() {
    let customBin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'pimp_my_lock']);
    if (GLib.file_test(customBin, GLib.FileTest.IS_EXECUTABLE)) {
        return [customBin];
    }
    let legacyWrapper = GLib.build_filenamev([GLib.get_home_dir(), 'pimp_my_lock_wrapper.sh']);
    if (GLib.file_test(legacyWrapper, GLib.FileTest.IS_EXECUTABLE)) {
        return [legacyWrapper];
    }
    return [FALLBACK_LOCK];
}

function _lock() {
    if (debounceTimeout !== null) {
        return;
    }
    debounceTimeout = Mainloop.timeout_add(420, function() {
        debounceTimeout = null;
        let cmd = _resolveLockCommand();
        try {
            let proc = Gio.Subprocess.new(cmd, 0);
            proc.wait_async(null, null);
        } catch (err) {
            logError(err, `[pimp_my_lock] failed to run ${cmd[0]}, falling back to ${FALLBACK_LOCK}`);
            let fallback = Gio.Subprocess.new([FALLBACK_LOCK], 0);
            fallback.wait_async(null, null);
        }
        return false;
    });
}

function init() {
    log(`initializing ${Me.metadata.name}`);
    return new Extension();
}
