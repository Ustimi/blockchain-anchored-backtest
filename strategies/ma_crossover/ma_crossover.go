//go:build wasip1

package main

import (
	"context"
	"encoding/json"
	"fmt"

	"github.com/knqyf263/go-plugin/types/known/emptypb"
	"github.com/rxtech-lab/argo-trading/pkg/strategy"
)

// MACrossoverStrategy: buy when the fast MA crosses above the slow MA,
// sell when the fast MA crosses below the slow MA.
//
// Note: unlike the repo's SMA example, this strategy does NOT rely on the
// host's MA indicator (which cannot distinguish two same-type indicators).
// It maintains a rolling window of closes in the cache and computes both MAs
// itself, then detects the crossover.
type MACrossoverStrategy struct {
	config Config
}

// Config is the JSON configuration for this strategy.
type Config struct {
	FastPeriod int     `json:"fastPeriod"`
	SlowPeriod int     `json:"slowPeriod"`
	Quantity   float64 `json:"quantity"`
}

type state struct {
	Closes        []float64 `json:"closes"`
	HasPrev       bool      `json:"has_prev"`
	PrevFastAbove bool      `json:"prev_fast_above"`
}

func main() {}

func init() {
	strategy.RegisterTradingStrategy(NewMACrossoverStrategy())
}

func NewMACrossoverStrategy() strategy.TradingStrategy {
	return &MACrossoverStrategy{}
}

func (s *MACrossoverStrategy) GetDescription(_ context.Context, _ *strategy.GetDescriptionRequest) (*strategy.GetDescriptionResponse, error) {
	return &strategy.GetDescriptionResponse{
		Description: "Buy when the fast MA crosses above the slow MA; sell when it crosses below.",
	}, nil
}

func (s *MACrossoverStrategy) Initialize(_ context.Context, req *strategy.InitializeRequest) (*emptypb.Empty, error) {
	var c Config
	if err := json.Unmarshal([]byte(req.Config), &c); err != nil {
		return nil, fmt.Errorf("parse config: %w", err)
	}
	if c.FastPeriod == 0 {
		c.FastPeriod = 5
	}
	if c.SlowPeriod == 0 {
		c.SlowPeriod = 20
	}
	if c.Quantity == 0 {
		c.Quantity = 1.0
	}
	if c.FastPeriod >= c.SlowPeriod {
		return nil, fmt.Errorf("fastPeriod must be < slowPeriod")
	}
	s.config = c
	return &emptypb.Empty{}, nil
}

func (s *MACrossoverStrategy) Name(_ context.Context, _ *strategy.NameRequest) (*strategy.NameResponse, error) {
	return &strategy.NameResponse{Name: "MACrossoverStrategy"}, nil
}

func (s *MACrossoverStrategy) GetConfigSchema(_ context.Context, _ *strategy.GetConfigSchemaRequest) (*strategy.GetConfigSchemaResponse, error) {
	return &strategy.GetConfigSchemaResponse{Schema: ""}, nil
}

func (s *MACrossoverStrategy) GetIdentifier(_ context.Context, _ *strategy.GetIdentifierRequest) (*strategy.GetIdentifierResponse, error) {
	return &strategy.GetIdentifierResponse{Identifier: "com.ustimi.ma-crossover"}, nil
}

func (s *MACrossoverStrategy) ProcessData(ctx context.Context, req *strategy.ProcessDataRequest) (*emptypb.Empty, error) {
	data := req.Data
	api := strategy.NewStrategyApi()
	cacheKey := "ma_crossover_" + data.Symbol

	// Load rolling state from cache.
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

	// Append this close and trim to the slow-period window.
	st.Closes = append(st.Closes, data.Close)
	if len(st.Closes) > s.config.SlowPeriod {
		st.Closes = st.Closes[len(st.Closes)-s.config.SlowPeriod:]
	}

	// Only act once we have enough data for both MAs.
	if len(st.Closes) >= s.config.SlowPeriod {
		fast := mean(st.Closes[len(st.Closes)-s.config.FastPeriod:])
		slow := mean(st.Closes)
		curAbove := fast > slow

		if st.HasPrev {
			if !st.PrevFastAbove && curAbove {
				if _, err := api.PlaceOrder(ctx, s.order(data, strategy.PurchaseType_PURCHASE_TYPE_BUY, "fast MA crossed above slow MA")); err != nil {
					return nil, fmt.Errorf("place buy order: %w", err)
				}
			} else if st.PrevFastAbove && !curAbove {
				if _, err := api.PlaceOrder(ctx, s.order(data, strategy.PurchaseType_PURCHASE_TYPE_SELL, "fast MA crossed below slow MA")); err != nil {
					return nil, fmt.Errorf("place sell order: %w", err)
				}
			}
		}
		st.HasPrev = true
		st.PrevFastAbove = curAbove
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

func (s *MACrossoverStrategy) order(data *strategy.MarketData, side strategy.PurchaseType, msg string) *strategy.ExecuteOrder {
	return &strategy.ExecuteOrder{
		Symbol:       data.Symbol,
		Side:         side,
		OrderType:    strategy.OrderType_ORDER_TYPE_LIMIT,
		Quantity:     s.config.Quantity,
		Price:        data.Close,
		Reason:       &strategy.Reason{Reason: "strategy", Message: msg},
		StrategyName: "MACrossoverStrategy",
	}
}

func mean(xs []float64) float64 {
	if len(xs) == 0 {
		return 0
	}
	var s float64
	for _, x := range xs {
		s += x
	}
	return s / float64(len(xs))
}
