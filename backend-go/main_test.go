package main

import (
	"encoding/binary"
	"strings"
	"testing"
	"time"
)

func packRecord24(
	unixSec uint32,
	sway10, lurch100, chatter100 int16,
	airMs, whipDeg10, landG100, totalJumps, surfAndDrop, dropperDrops uint16,
	vSpeedCmps int16,
) []byte {
	b := make([]byte, 24)
	binary.LittleEndian.PutUint32(b[0:4], unixSec)
	binary.LittleEndian.PutUint16(b[4:6], uint16(sway10))
	binary.LittleEndian.PutUint16(b[6:8], uint16(lurch100))
	binary.LittleEndian.PutUint16(b[8:10], uint16(chatter100))
	binary.LittleEndian.PutUint16(b[10:12], airMs)
	binary.LittleEndian.PutUint16(b[12:14], whipDeg10)
	binary.LittleEndian.PutUint16(b[14:16], landG100)
	binary.LittleEndian.PutUint16(b[16:18], totalJumps)
	binary.LittleEndian.PutUint16(b[18:20], surfAndDrop)
	binary.LittleEndian.PutUint16(b[20:22], dropperDrops)
	binary.LittleEndian.PutUint16(b[22:24], uint16(vSpeedCmps))
	return b
}

func TestParseBinaryPodLog24AndSummarize(t *testing.T) {
	t0 := uint32(1767000000)
	var raw []byte
	// Second 0: Climbing (+1.50 m/s = +150 cm/s), Dirt (1), Dropper UP (0)
	raw = append(raw, packRecord24(t0, 42, 8, 15, 0, 0, 0, 0, (1<<8)|0, 0, 150)...)
	// Second 1: Descending (-2.25 m/s = -225 cm/s), Rock (4), Dropper DOWN (2), Jump!
	raw = append(raw, packRecord24(t0+1, 68, 12, 95, 480, 185, 240, 1, (4<<8)|2, 1, -225)...)

	recs := parseBinaryPodLog(raw)
	if len(recs) != 2 {
		t.Fatalf("expected 2 records, got %d", len(recs))
	}
	if recs[0].VSpeedMps != 1.50 || recs[1].VSpeedMps != -2.25 {
		t.Fatalf("unexpected vSpeed decode: %+v, %+v", recs[0].VSpeedMps, recs[1].VSpeedMps)
	}
	if recs[1].Surface != 4 || recs[1].DropperState != 2 || recs[1].AirSec != 0.48 {
		t.Fatalf("unexpected MTB fields: %+v", recs[1])
	}

	act := StravaActivity{
		ID:        99,
		StartDate: time.Unix(int64(t0), 0),
	}
	var streams StreamSet
	streams.Time.Data = []int{0, 1}
	streams.Watts.Data = []float64{250, 0}
	streams.Moving.Data = []bool{true, true}

	summary := summarizeAndJoin(act, streams, recs)
	if !strings.Contains(summary, "Baro: +2m/-2m") {
		t.Fatalf("expected barometric climb/descent in summary, got: %s", summary)
	}
	if !strings.Contains(summary, "Jumps: 1 (Max 0.48s, 18° whip, 2.4G)") {
		t.Fatalf("expected jump summary, got: %s", summary)
	}
}
