import Toybox.Application;
import Toybox.Activity;
import Toybox.BluetoothLowEnergy;
import Toybox.FitContributor;
import Toybox.Lang;
import Toybox.WatchUi;

class SaddlePodFieldView extends WatchUi.SimpleDataField {
    private var _ble as SaddlePodBleDelegate;
    private var _fSway as FitContributor.Field;
    private var _fLurch as FitContributor.Field;
    private var _fEff as FitContributor.Field;
    private var _fChatter as FitContributor.Field;
    private var _fAir as FitContributor.Field;
    private var _fWhip as FitContributor.Field;
    private var _fLand as FitContributor.Field;
    private var _fJumps as FitContributor.Field;
    private var _fSurf as FitContributor.Field;
    private var _fDropPos as FitContributor.Field;
    private var _fDrops as FitContributor.Field;
    private var _fVSpeed as FitContributor.Field;

    private var _holdTicks as Number = 0;
    private var _lastAir as Float = 0.0f;
    private var _lastWhip as Float = 0.0f;

    public function initialize(ble as SaddlePodBleDelegate) {
        SimpleDataField.initialize();
        label = "EFF | SWAY | DROP";
        _ble = ble;

        _fSway    = createField("sway",     0,  FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "deg" });
        _fLurch   = createField("lurch",    1,  FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "G" });
        _fEff     = createField("stab_eff", 2,  FitContributor.DATA_TYPE_UINT16, { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "W/G" });
        _fChatter = createField("chatter",  3,  FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "G" });
        _fAir     = createField("air_time", 4,  FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "s" });
        _fWhip    = createField("whip",     5,  FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "deg" });
        _fLand    = createField("land_g",   6,  FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "G" });
        _fJumps   = createField("jumps",    7,  FitContributor.DATA_TYPE_UINT16, { :mesgType => FitContributor.MESG_TYPE_SESSION, :units => "jumps" });
        _fSurf    = createField("surface",  8,  FitContributor.DATA_TYPE_UINT8,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "cls" });
        _fDropPos = createField("drop_pos", 9,  FitContributor.DATA_TYPE_UINT8,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "pos" });
        _fDrops   = createField("drops",    10, FitContributor.DATA_TYPE_UINT16, { :mesgType => FitContributor.MESG_TYPE_SESSION, :units => "drops" });
        _fVSpeed  = createField("v_speed",  11, FitContributor.DATA_TYPE_FLOAT,  { :mesgType => FitContributor.MESG_TYPE_RECORD,  :units => "m/s" });
    }

    public function compute(info as Activity.Info) as Numeric or Duration or String or Null {
        if (!_ble.connected) { return "POD SCAN"; }
        if (!_ble.hasData)   { return "POD WAIT"; }

        var watts = (info.currentPower != null) ? (info.currentPower as Number) : 0;
        var wastePenalty = 1.0f + (_ble.lurchG * 4.0f) + (_ble.swayDeg * 0.08f);
        var effScore = (watts > 0) ? (watts / wastePenalty).toNumber() : 0;

        if (info.timerState == Activity.TIMER_STATE_ON) {
            _fSway.setData(_ble.swayDeg);
            _fLurch.setData(_ble.lurchG);
            _fEff.setData(effScore);
            _fChatter.setData(_ble.chatterG);
            _fAir.setData(_ble.airSec);
            _fWhip.setData(_ble.whipDeg);
            _fLand.setData(_ble.landG);
            _fJumps.setData(_ble.jumpCount);
            _fSurf.setData(_ble.surfaceCode);
            _fDropPos.setData(_ble.dropperPos);
            _fDrops.setData(_ble.dropperCount);
            _fVSpeed.setData(_ble.vSpeedMps);
        }

        if (_ble.airSec > 0.0f) {
            _lastAir = _ble.airSec;
            _lastWhip = _ble.whipDeg;
            _holdTicks = 5;
        }
        if (_holdTicks > 0) {
            _holdTicks--;
            return "AIR " + _lastAir.format("%.2f") + "s " + _lastWhip.format("%.0f") + "°";
        }

        var dTag = (_ble.dropperPos == 2) ? "DN" : ((_ble.dropperPos == 1) ? "MD" : "UP");
        return effScore.toString() + " | " + _ble.swayDeg.format("%.1f") + "° | " + dTag;
    }
}

class SaddlePodApp extends Application.AppBase {
    private var _ble as SaddlePodBleDelegate?;

    public function initialize() {
        AppBase.initialize();
    }

    public function onStart(state as Dictionary?) as Void {
        _ble = new SaddlePodBleDelegate();
        BluetoothLowEnergy.setDelegate(_ble);
        _ble.registerPodProfile();
    }

    public function onStop(state as Dictionary?) as Void {
        if (_ble != null) { _ble.close(); }
    }

    public function getInitialView() as [Views] or [Views, InputDelegates] {
        return [new SaddlePodFieldView(_ble as SaddlePodBleDelegate)];
    }
}
