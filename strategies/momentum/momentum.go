//go:build wasip1

package main

import (
	"context"
	"encoding/json"
	"fmt"
	"sort"

	"github.com/knqyf263/go-plugin/types/known/emptypb"
	"github.com/rxtech-lab/argo-trading/pkg/strategy"
)

// MomentumStrategy: cross-sectional momentum across a universe of symbols.
// Every `rebalance` bars, rank symbols by their return over the past `lookback`
// bars and hold the top `topN` equally; sell symbols that drop out.
//
// The engine feeds one MarketData per (symbol, bar), ordered by time, so the
// strategy keeps all symbols' rolling closes in the cache and rebalances when
// a new bar begins (using only data up to the previous, complete bar).
type MomentumStrategy struct {
	config Config
}

type Config struct {
	Universe  []string `json:"universe"`
	Lookback  int      `json:"lookback"`
	TopN      int      `json:"topN"`
	Rebalance int      `json:"rebalance"`
	Quantity  float64  `json:"quantity"`
}

type state struct {
	Closes        map[string][]float64 `json:"closes"`
	Held          []string             `json:"held"`
	LastTime      int64                `json:"last_time"`
	BarCount      int                  `json:"bar_count"`
	LastRebalance int                  `json:"last_rebalance"`
}

func main() {}

func init() {
	strategy.RegisterTradingStrategy(NewMomentumStrategy())
}

func NewMomentumStrategy() strategy.TradingStrategy {
	return &MomentumStrategy{}
}

func (s *MomentumStrategy) GetDescription(_ context.Context, _ *strategy.GetDescriptionRequest) (*strategy.GetDescriptionResponse, error) {
	return &strategy.GetDescriptionResponse{
		Description: "Cross-sectional momentum: every rebalance period, hold the top-N symbols by past return.",
	}, nil
}

func (s *MomentumStrategy) Initialize(_ context.Context, req *strategy.InitializeRequest) (*emptypb.Empty, error) {
	var c Config
	if err := json.Unmarshal([]byte(req.Config), &c); err != nil {
		return nil, fmt.Errorf("parse config: %w", err)
	}
	if c.Lookback <= 0 {
		c.Lookback = 60
	}
	if c.TopN <= 0 {
		c.TopN = 2
	}
	if c.Rebalance <= 0 {
		c.Rebalance = 30
	}
	if c.Quantity == 0 {
		c.Quantity = 1.0
	}
	if len(c.Universe) == 0 {
		return nil, fmt.Errorf("universe must be configured")
	}
	if c.TopN > len(c.Universe) {
		return nil, fmt.Errorf("topN must be <= len(universe)")
	}
	s.config = c
	return &emptypb.Empty{}, nil
}

func (s *MomentumStrategy) Name(_ context.Context, _ *strategy.NameRequest) (*strategy.NameResponse, error) {
	return &strategy.NameResponse{Name: "MomentumStrategy"}, nil
}

func (s *MomentumStrategy) GetConfigSchema(_ context.Context, _ *strategy.GetConfigSchemaRequest) (*strategy.GetConfigSchemaResponse, error) {
	return &strategy.GetConfigSchemaResponse{Schema: ""}, nil
}

func (s *MomentumStrategy) GetIdentifier(_ context.Context, _ *strategy.GetIdentifierRequest) (*strategy.GetIdentifierResponse, error) {
	return &strategy.GetIdentifierResponse{Identifier: "com.ustimi.momentum"}, nil
}

func (s *MomentumStrategy) ProcessData(ctx context.Context, req *strategy.ProcessDataRequest) (*emptypb.Empty, error) {
	data := req.Data
	api := strategy.NewStrategyApi()
	cacheKey := "momentum_state"

	var st state
	resp, err := api.GetCache(ctx, &strategy.GetRequest{Key: cacheKey})
	if err != nil {
		return nil, fmt.Errorf("get cache: %w", err)
	}
	if resp.Value != "" {
		if err := json.Unmarshal([]byte(resp.Value), &st); err != nil {
			return nil, fmt.Errorf("unmarshal state: %w", err)
		}
	}
	if st.Closes == nil {
		st.Closes = map[string][]float64{}
	}

	// Detect the start of a new bar (data is ordered by time across symbols).
	var t int64
	if data.Time != nil {
		t = data.Time.AsTime().Unix()
	}
	if t != st.LastTime {
		// The previous bar is complete for all symbols; rebalance if due.
		if st.BarCount > 0 && st.BarCount-st.LastRebalance >= s.config.Rebalance {
			if err := s.rebalance(ctx, api, &st); err != nil {
				return nil, err
			}
		}
		st.BarCount++
		st.LastTime = t
	}

	// Append this close and trim to lookback+1.
	st.Closes[data.Symbol] = append(st.Closes[data.Symbol], data.Close)
	maxLen := s.config.Lookback + 1
	if len(st.Closes[data.Symbol]) > maxLen {
		st.Closes[data.Symbol] = st.Closes[data.Symbol][len(st.Closes[data.Symbol])-maxLen:]
	}

	b, err := json.Marshal(st)
	if err != nil {
		return nil, fmt.Errorf("marshal state: %w", err)
	}
	if _, err := api.SetCache(ctx, &strategy.SetRequest{Key: cacheKey, Value: string(b)}); err != nil {
		return nil, fmt.Errorf("set cache: %w", err)
	}

	return &emptypb.Empty{}, nil
}

func (s *MomentumStrategy) rebalance(ctx context.Context, api strategy.StrategyApi, st *state) error {
	// Wait until every symbol has enough history.
	if len(st.Closes) < len(s.config.Universe) {
		return nil
	}
	for _, sym := range s.config.Universe {
		if len(st.Closes[sym]) < s.config.Lookback+1 {
			return nil
		}
	}

	// Momentum = return over the lookback window (oldest -> newest in the window).
	type kv struct {
		sym string
		mom float64
	}
	var ranked []kv
	for _, sym := range s.config.Universe {
		cs := st.Closes[sym]
		ranked = append(ranked, kv{sym, cs[len(cs)-1]/cs[0] - 1.0})
	}
	sort.Slice(ranked, func(i, j int) bool { return ranked[i].mom > ranked[j].mom })

	top := map[string]bool{}
	for i := 0; i < s.config.TopN && i < len(ranked); i++ {
		top[ranked[i].sym] = true
	}

	held := map[string]bool{}
	for _, h := range st.Held {
		held[h] = true
	}

	for _, sym := range s.config.Universe {
		price := st.Closes[sym][len(st.Closes[sym])-1]
		if top[sym] && !held[sym] {
			if _, err := api.PlaceOrder(ctx, s.order(sym, strategy.PurchaseType_PURCHASE_TYPE_BUY, "enter momentum top", price)); err != nil {
				return fmt.Errorf("place buy order: %w", err)
			}
		} else if !top[sym] && held[sym] {
			if _, err := api.PlaceOrder(ctx, s.order(sym, strategy.PurchaseType_PURCHASE_TYPE_SELL, "exit momentum", price)); err != nil {
				return fmt.Errorf("place sell order: %w", err)
			}
		}
	}

	var newHeld []string
	for _, sym := range s.config.Universe {
		if top[sym] {
			newHeld = append(newHeld, sym)
		}
	}
	st.Held = newHeld
	st.LastRebalance = st.BarCount

	return nil
}

func (s *MomentumStrategy) order(sym string, side strategy.PurchaseType, msg string, price float64) *strategy.ExecuteOrder {
	return &strategy.ExecuteOrder{
		Symbol:       sym,
		Side:         side,
		OrderType:    strategy.OrderType_ORDER_TYPE_LIMIT,
		Quantity:     s.config.Quantity,
		Price:        price,
		Reason:       &strategy.Reason{Reason: "strategy", Message: msg},
		StrategyName: "MomentumStrategy",
	}
}
