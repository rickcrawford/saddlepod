import Toybox.BluetoothLowEnergy;
import Toybox.Lang;

class SaddlePodBleDelegate extends BluetoothLowEnergy.BleDelegate {
    const SVC_UUID = BluetoothLowEnergy.stringToUuid("6E400001-B5A3-F393-E0A9-E50E24DCCA9E");
    const CHR_UUID = BluetoothLowEnergy.stringToUuid("6E400003-B5A3-F393-E0A9-E50E24DCCA9E");

    public var connected as Boolean = false;
    public var hasData as Boolean = false;

    public var swayDeg as Float = 0.0f;
    public var lurchG as Float = 0.0f;
    public var chatterG as Float = 0.0f;
    public var airSec as Float = 0.0f;
    public var whipDeg as Float = 0.0f;
    public var landG as Float = 0.0f;
    public var jumpCount as Number = 0;
    public var surfaceCode as Number = 0;
    public var dropperPos as Number = 0;
    public var dropperCount as Number = 0;
    public var vSpeedMps as Float = 0.0f;

    private var _device as BluetoothLowEnergy.Device?;

    public function initialize() {
        BleDelegate.initialize();
    }

    public function registerPodProfile() as Void {
        var profile = {
            :uuid => SVC_UUID,
            :characteristics => [{
                :uuid => CHR_UUID,
                :descriptors => [BluetoothLowEnergy.cccdUuid()]
            }]
        };
        BluetoothLowEnergy.registerProfile(profile);
    }

    public function onProfileRegister(uuid as BluetoothLowEnergy.Uuid, status as BluetoothLowEnergy.Status) as Void {
        if (status == BluetoothLowEnergy.STATUS_SUCCESS) {
            BluetoothLowEnergy.setScanState(BluetoothLowEnergy.SCAN_STATE_SCANNING);
        }
    }

    public function onScanResults(scanResults as BluetoothLowEnergy.Iterator) as Void {
        for (var res = scanResults.next() as BluetoothLowEnergy.ScanResult?; res != null; res = scanResults.next() as BluetoothLowEnergy.ScanResult?) {
            if (_hasService(res.getServiceUuids(), SVC_UUID)) {
                BluetoothLowEnergy.setScanState(BluetoothLowEnergy.SCAN_STATE_OFF);
                _device = BluetoothLowEnergy.pairDevice(res);
                break;
            }
        }
    }

    private function _hasService(iter as BluetoothLowEnergy.Iterator, target as BluetoothLowEnergy.Uuid) as Boolean {
        for (var u = iter.next() as BluetoothLowEnergy.Uuid?; u != null; u = iter.next() as BluetoothLowEnergy.Uuid?) {
            if (u.equals(target)) { return true; }
        }
        return false;
    }

    public function onConnectedStateChanged(device as BluetoothLowEnergy.Device, state as BluetoothLowEnergy.ConnectionState) as Void {
        if (state == BluetoothLowEnergy.CONNECTION_STATE_CONNECTED) {
            connected = true;
            _device = device;
            var svc = device.getService(SVC_UUID);
            if (svc != null) {
                var chr = svc.getCharacteristic(CHR_UUID);
                if (chr != null) {
                    var cccd = chr.getDescriptor(BluetoothLowEnergy.cccdUuid());
                    if (cccd != null) {
                        cccd.requestWrite([0x01, 0x00]b);
                    }
                }
            }
        } else {
            connected = false;
            hasData = false;
            _device = null;
            BluetoothLowEnergy.setScanState(BluetoothLowEnergy.SCAN_STATE_SCANNING);
        }
    }

    public function onCharacteristicChanged(characteristic as BluetoothLowEnergy.Characteristic, value as ByteArray) as Void {
        if (value.size() >= 18) {
            swayDeg      = value.decodeNumber(Lang.NUMBER_FORMAT_SINT16, { :offset => 0,  :endianness => Lang.ENDIAN_LITTLE }) / 10.0f;
            lurchG       = value.decodeNumber(Lang.NUMBER_FORMAT_SINT16, { :offset => 2,  :endianness => Lang.ENDIAN_LITTLE }) / 100.0f;
            chatterG     = value.decodeNumber(Lang.NUMBER_FORMAT_SINT16, { :offset => 4,  :endianness => Lang.ENDIAN_LITTLE }) / 100.0f;
            airSec       = value.decodeNumber(Lang.NUMBER_FORMAT_UINT16, { :offset => 6,  :endianness => Lang.ENDIAN_LITTLE }) / 1000.0f;
            whipDeg      = value.decodeNumber(Lang.NUMBER_FORMAT_UINT16, { :offset => 8,  :endianness => Lang.ENDIAN_LITTLE }) / 10.0f;
            landG        = value.decodeNumber(Lang.NUMBER_FORMAT_UINT16, { :offset => 10, :endianness => Lang.ENDIAN_LITTLE }) / 100.0f;
            jumpCount    = value.decodeNumber(Lang.NUMBER_FORMAT_UINT16, { :offset => 12, :endianness => Lang.ENDIAN_LITTLE });
            var packed   = value.decodeNumber(Lang.NUMBER_FORMAT_UINT16, { :offset => 14, :endianness => Lang.ENDIAN_LITTLE });
            surfaceCode  = (packed >> 8) & 0xFF;
            dropperPos   = packed & 0xFF;
            dropperCount = value.decodeNumber(Lang.NUMBER_FORMAT_UINT16, { :offset => 16, :endianness => Lang.ENDIAN_LITTLE });
            if (value.size() >= 20) {
                vSpeedMps = value.decodeNumber(Lang.NUMBER_FORMAT_SINT16, { :offset => 18, :endianness => Lang.ENDIAN_LITTLE }) / 100.0f;
            }
            hasData = true;
        }
    }

    public function close() as Void {
        BluetoothLowEnergy.setScanState(BluetoothLowEnergy.SCAN_STATE_OFF);
        if (_device != null) {
            BluetoothLowEnergy.unpairDevice(_device);
            _device = null;
        }
    }
}
