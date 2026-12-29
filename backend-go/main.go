package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"math"
	"net/http"
	"os"
	"sync"
	"time"
)

const recordSize = 24
const legacyRecordSize = 22

type PodRecord struct {
	UnixSec      uint32
	SwayDeg      float64
	LurchG       float64
	ChatterG     float64
	AirSec       float64
	WhipDeg      float64
	LandG        float64
	TotalJumps   uint16
	Surface      uint8
	DropperState uint8
	DropperDrops uint16
	VSpeedMps    float64
}

type StravaWebhookEvent struct {
	ObjectType string `json:"object_type"`
	AspectType string `json:"aspect_type"`
	ObjectID   int64  `json:"object_id"`
	OwnerID    int64  `json:"owner_id"`
}

type StravaActivity struct {
	ID          int64     `json:"id"`
	StartDate   time.Time `json:"start_date"`
	ElapsedTime int       `json:"elapsed_time"`
	Description string    `json:"description"`
}

type StreamSet struct {
	Time   struct{ Data []int `json:"data"` }     `json:"time"`
	Watts  struct{ Data []float64 `json:"data"` } `json:"watts"`
	Moving struct{ Data []bool `json:"data"` }    `json:"moving"`
}

type Server struct {
	log         *slog.Logger
	stravaBase  string
	verifyToken string
	httpClient  *http.Client

	mu             sync.RWMutex
	podLogs        map[int64][]PodRecord
	pendingActID   map[int64]int64
	athleteTokens  map[int64]string
}

func parseBinaryPodLog(raw []byte) []PodRecord {
	stride := recordSize
	if len(raw) > 0 && len(raw)%recordSize != 0 && len(raw)%legacyRecordSize == 0 {
		stride = legacyRecordSize
	}
	n := len(raw) / stride
	out := make([]PodRecord, 0, n)
	for i := 0; i+stride <= len(raw); i += stride {
		b := raw[i : i+stride]
		packed := binary.LittleEndian.Uint16(b[18:20])
		var vSpeed float64
		if stride >= recordSize {
			vSpeed = float64(int16(binary.LittleEndian.Uint16(b[22:24]))) / 100.0
		}
		out = append(out, PodRecord{
			UnixSec:      binary.LittleEndian.Uint32(b[0:4]),
			SwayDeg:      float64(int16(binary.LittleEndian.Uint16(b[4:6]))) / 10.0,
			LurchG:       float64(int16(binary.LittleEndian.Uint16(b[6:8]))) / 100.0,
			ChatterG:     float64(int16(binary.LittleEndian.Uint16(b[8:10]))) / 100.0,
			AirSec:       float64(binary.LittleEndian.Uint16(b[10:12])) / 1000.0,
			WhipDeg:      float64(binary.LittleEndian.Uint16(b[12:14])) / 10.0,
			LandG:        float64(binary.LittleEndian.Uint16(b[14:16])) / 100.0,
			TotalJumps:   binary.LittleEndian.Uint16(b[16:18]),
			Surface:      uint8(packed >> 8),
			DropperState: uint8(packed & 0xFF),
			DropperDrops: binary.LittleEndian.Uint16(b[20:22]),
			VSpeedMps:    vSpeed,
		})
	}
	return out
}

func resolveStartOffset(recs []PodRecord, actStartUnix int64, stravaTime []int, moving []bool) map[int64]PodRecord {
	byUnix := make(map[int64]PodRecord, len(recs))
	if len(recs) == 0 {
		return byUnix
	}
	if recs[0].UnixSec > 1704067200 {
		for _, r := range recs {
			byUnix[int64(r.UnixSec)] = r
		}
		return byUnix
	}

	stravaMoveAt := make(map[int64]bool, len(stravaTime))
	for i, t := range stravaTime {
		if i < len(moving) {
			stravaMoveAt[actStartUnix+int64(t)] = moving[i]
		}
	}
	baseBoot := int64(recs[0].UnixSec)
	bestShift, bestScore := actStartUnix, -1
	for shift := actStartUnix - 300; shift <= actStartUnix+300; shift++ {
		score := 0
		for _, r := range recs {
			podActive := r.SwayDeg > 1.2 || r.ChatterG > 0.05
			if mv, ok := stravaMoveAt[shift+(int64(r.UnixSec)-baseBoot)]; ok && mv == podActive {
				score++
			}
		}
		if score > bestScore {
			bestScore = score
			bestShift = shift
		}
	}
	for _, r := range recs {
		byUnix[bestShift+(int64(r.UnixSec)-baseBoot)] = r
	}
	return byUnix
}

func summarizeAndJoin(act StravaActivity, streams StreamSet, recs []PodRecord) string {
	startUnix := act.StartDate.Unix()
	podAt := resolveStartOffset(recs, startUnix, streams.Time.Data, streams.Moving.Data)

	var effSum, swaySum, maxAir, maxWhip, maxLand, climbM, descentM float64
	var effCount, matched int
	var jumps, drops uint16
	var surfCounts [5]int

	for i, relSec := range streams.Time.Data {
		p, ok := podAt[startUnix+int64(relSec)]
		if !ok {
			continue
		}
		matched++
		swaySum += p.SwayDeg
		if p.VSpeedMps > 0.08 {
			climbM += p.VSpeedMps
		} else if p.VSpeedMps < -0.08 {
			descentM += -p.VSpeedMps
		}
		if p.Surface < 5 {
			surfCounts[p.Surface]++
		}
		if p.AirSec > maxAir {
			maxAir = p.AirSec
		}
		if p.WhipDeg > maxWhip {
			maxWhip = p.WhipDeg
		}
		if p.LandG > maxLand {
			maxLand = p.LandG
		}
		if p.TotalJumps > jumps {
			jumps = p.TotalJumps
		}
		if p.DropperDrops > drops {
			drops = p.DropperDrops
		}
		if i < len(streams.Watts.Data) && streams.Watts.Data[i] > 25 {
			penalty := 1.0 + (p.LurchG * 4.0) + (p.SwayDeg * 0.08)
			effSum += streams.Watts.Data[i] / penalty
			effCount++
		}
	}
	if matched == 0 {
		return ""
	}

	avgSway := swaySum / float64(matched)
	avgEff := 0
	if effCount > 0 {
		avgEff = int(math.Round(effSum / float64(effCount)))
	}
	pct := func(c int) int { return int(math.Round(float64(c) * 100.0 / float64(matched))) }

	baroSegment := ""
	if climbM >= 1.0 || descentM >= 1.0 {
		baroSegment = fmt.Sprintf(" | Baro: +%dm/-%dm", int(math.Round(climbM)), int(math.Round(descentM)))
	}

	return fmt.Sprintf(
		"SaddlePod • Stab Eff: %d W/G | Sway: %.1f° avg | Jumps: %d (Max %.2fs, %.0f° whip, %.1fG) | Dropper: %dx%s | Smooth %d%% · Dirt %d%% · Gravel %d%% · Wash %d%% · Chunk %d%%",
		avgEff, avgSway, jumps, maxAir, maxWhip, maxLand, drops, baroSegment,
		pct(surfCounts[0]), pct(surfCounts[1]), pct(surfCounts[2]), pct(surfCounts[3]), pct(surfCounts[4]),
	)
}

func (s *Server) handlePodUpload(w http.ResponseWriter, r *http.Request) {
	var athleteID int64
	fmt.Sscanf(r.URL.Query().Get("athlete_id"), "%d", &athleteID)
	raw, err := io.ReadAll(io.LimitReader(r.Body, 4<<20))
	if err != nil || athleteID == 0 {
		http.Error(w, "invalid upload", http.StatusBadRequest)
		return
	}
	recs := parseBinaryPodLog(raw)
	s.mu.Lock()
	s.podLogs[athleteID] = append(s.podLogs[athleteID], recs...)
	pendingID := s.pendingActID[athleteID]
	s.mu.Unlock()

	s.log.Info("ingested pod binary log", "athlete_id", athleteID, "records", len(recs))
	w.WriteHeader(http.StatusAccepted)

	if pendingID != 0 {
		go s.enrichActivity(context.Background(), athleteID, pendingID)
	}
}

func (s *Server) handleStravaWebhook(w http.ResponseWriter, r *http.Request) {
	if r.Method == http.MethodGet {
		if r.URL.Query().Get("hub.verify_token") != s.verifyToken {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]string{
			"hub.challenge": r.URL.Query().Get("hub.challenge"),
		})
		return
	}

	var evt StravaWebhookEvent
	if err := json.NewDecoder(r.Body).Decode(&evt); err != nil {
		http.Error(w, "bad payload", http.StatusBadRequest)
		return
	}
	w.WriteHeader(http.StatusOK)

	if evt.ObjectType == "activity" && evt.AspectType == "create" {
		s.mu.Lock()
		s.pendingActID[evt.OwnerID] = evt.ObjectID
		s.mu.Unlock()
		go s.enrichActivity(context.Background(), evt.OwnerID, evt.ObjectID)
	}
}

func (s *Server) enrichActivity(ctx context.Context, athleteID, activityID int64) {
	s.mu.RLock()
	token := s.athleteTokens[athleteID]
	recs := s.podLogs[athleteID]
	s.mu.RUnlock()
	if token == "" || len(recs) == 0 {
		s.log.Info("awaiting both token and pod binary upload", "athlete_id", athleteID, "activity_id", activityID)
		return
	}

	getJSON := func(path string, dst any) error {
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, s.stravaBase+path, nil)
		req.Header.Set("Authorization", "Bearer "+token)
		resp, err := s.httpClient.Do(req)
		if err != nil {
			return err
		}
		defer resp.Body.Close()
		return json.NewDecoder(resp.Body).Decode(dst)
	}

	var act StravaActivity
	if err := getJSON(fmt.Sprintf("/activities/%d", activityID), &act); err != nil {
		s.log.Error("fetch activity failed", "err", err)
		return
	}
	var streams StreamSet
	streamPath := fmt.Sprintf("/activities/%d/streams?keys=time,watts,moving&key_by_type=true", activityID)
	if err := getJSON(streamPath, &streams); err != nil {
		s.log.Error("fetch streams failed", "err", err)
		return
	}

	summary := summarizeAndJoin(act, streams, recs)
	if summary == "" {
		return
	}

	newDesc := summary
	if act.Description != "" {
		newDesc = act.Description + "\n\n" + summary
	}
	body, _ := json.Marshal(map[string]string{"description": newDesc})
	req, _ := http.NewRequestWithContext(ctx, http.MethodPut, fmt.Sprintf("%s/activities/%d", s.stravaBase, activityID), bytes.NewReader(body))
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := s.httpClient.Do(req)
	if err != nil {
		s.log.Error("update strava description failed", "err", err)
		return
	}
	defer resp.Body.Close()

	s.mu.Lock()
	delete(s.pendingActID, athleteID)
	s.mu.Unlock()
	s.log.Info("enriched strava activity", "activity_id", activityID, "summary", summary)
}

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	baseURL := os.Getenv("STRAVA_BASE_URL")
	if baseURL == "" {
		baseURL = "https://api-v3.strava.com"
	}

	srv := &Server{
		log:           logger,
		stravaBase:    baseURL,
		verifyToken:   os.Getenv("STRAVA_VERIFY_TOKEN"),
		httpClient:    &http.Client{Timeout: 10 * time.Second},
		podLogs:       make(map[int64][]PodRecord),
		pendingActID:  make(map[int64]int64),
		athleteTokens: make(map[int64]string),
	}

	mux := http.NewServeMux()
	mux.HandleFunc("/api/pod-logs", srv.handlePodUpload)
	mux.HandleFunc("/webhooks/strava", srv.handleStravaWebhook)

	logger.Info("starting saddlepod sync server", "addr", ":8080", "strava_base", baseURL)
	_ = http.ListenAndServe(":8080", mux)
}
