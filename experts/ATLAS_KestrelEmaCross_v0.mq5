//+------------------------------------------------------------------+
//| ATLAS_KestrelEmaCross_v0.mq5                                      |
//| ATLAS research adaptation — Strategy Tester only                   |
//| Upstream: kestrelquant/mt5-ea-framework                            |
//| Upstream commit: 90a2e398151053dca54c09ae29740af39b05b0ae         |
//| License: MIT — see ATLAS_KestrelEmaCross_v0.LICENSE                |
//| Hypothesis only; not validated; no profit guarantee.               |
//+------------------------------------------------------------------+
#property copyright "Adaptation (c) 2026 ATLAS AI research; upstream (c) kestrelquant"
#property link "https://github.com/kestrelquant/mt5-ea-framework"
#property version "1.00"
#property tester_only

#include <Trade\Trade.mqh>

#define RISK_CAP_PERCENT 0.5

enum SIGNAL
{
   SIGNAL_NONE,
   SIGNAL_BUY,
   SIGNAL_SELL
};

input group "Entry"
input int InpFastEMA = 20;
input int InpSlowEMA = 50;
input int InpAtrPeriod = 14;
input int InpTimeframe = 16385; // PERIOD_H1

input group "Risk"
input double InpRiskPercent = 0.5;
input double InpAtrSlMult = 2.0;
input double InpRewardRisk = 2.0;
input double InpMaxLot = 5.0;
input int InpMagic = 20261212;
input string InpTradeComment = "ATLAS_KestrelEmaCross_v0";

CTrade trade;
int hFast = INVALID_HANDLE;
int hSlow = INVALID_HANDLE;
int hAtr = INVALID_HANDLE;
datetime lastBarTime = 0;
bool positionWasOpen = false;

//+------------------------------------------------------------------+
int OnInit()
{
   if(MQLInfoInteger(MQL_TESTER) != 1)
   {
      Print("[ATLAS-KESTREL] DECLINE: EA hanya boleh berjalan di Strategy Tester.");
      return INIT_FAILED;
   }
   if(InpRiskPercent <= 0.0 || InpRiskPercent > RISK_CAP_PERCENT)
   {
      Print("[ATLAS-KESTREL] DECLINE: risk ", InpRiskPercent, "% melebihi cap ", RISK_CAP_PERCENT, "%.");
      return INIT_FAILED;
   }
   if(InpFastEMA < 2 || InpSlowEMA <= InpFastEMA || InpAtrPeriod < 2)
   {
      Print("[ATLAS-KESTREL] DECLINE: periode indikator tidak valid.");
      return INIT_FAILED;
   }
   if(InpAtrSlMult <= 0.0 || InpRewardRisk <= 0.0 || InpMaxLot <= 0.0)
   {
      Print("[ATLAS-KESTREL] DECLINE: parameter risiko/exit tidak valid.");
      return INIT_FAILED;
   }

   trade.SetExpertMagicNumber((ulong)InpMagic);
   trade.SetDeviationInPoints(20);
   trade.SetTypeFillingBySymbol(_Symbol);

   hFast = iMA(_Symbol, (ENUM_TIMEFRAMES)InpTimeframe, InpFastEMA, 0, MODE_EMA, PRICE_CLOSE);
   hSlow = iMA(_Symbol, (ENUM_TIMEFRAMES)InpTimeframe, InpSlowEMA, 0, MODE_EMA, PRICE_CLOSE);
   hAtr = iATR(_Symbol, (ENUM_TIMEFRAMES)InpTimeframe, InpAtrPeriod);
   if(hFast == INVALID_HANDLE || hSlow == INVALID_HANDLE || hAtr == INVALID_HANDLE)
   {
      Print("[ATLAS-KESTREL] DECLINE: gagal membuat handle indikator.");
      return INIT_FAILED;
   }

   lastBarTime = iTime(_Symbol, (ENUM_TIMEFRAMES)InpTimeframe, 0);
   Print("[ATLAS-KESTREL] INIT OK symbol=", _Symbol, " risk%=", InpRiskPercent, " magic=", InpMagic);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   if(hFast != INVALID_HANDLE) IndicatorRelease(hFast);
   if(hSlow != INVALID_HANDLE) IndicatorRelease(hSlow);
   if(hAtr != INVALID_HANDLE) IndicatorRelease(hAtr);
}

//+------------------------------------------------------------------+
bool HasOpenPosition()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) == _Symbol &&
         PositionGetInteger(POSITION_MAGIC) == (long)InpMagic)
         return true;
   }
   return false;
}

//+------------------------------------------------------------------+
int EmaSignal()
{
   double fast[3], slow[3];
   if(CopyBuffer(hFast, 0, 0, 3, fast) != 3) return SIGNAL_NONE;
   if(CopyBuffer(hSlow, 0, 0, 3, slow) != 3) return SIGNAL_NONE;

   // Indeks 0 = candle berjalan (tidak dipakai).
   // Indeks 1 = candle terakhir yang sudah tertutup; indeks 2 = candle sebelum itu.
   if(fast[1] > slow[1] && fast[2] <= slow[2]) return SIGNAL_BUY;
   if(fast[1] < slow[1] && fast[2] >= slow[2]) return SIGNAL_SELL;
   return SIGNAL_NONE;
}

//+------------------------------------------------------------------+
double LotByRisk(double slDistance, string &reason)
{
   reason = "";
   if(slDistance <= 0.0)
   {
      reason = "SKIP_INVALID_SL";
      return 0.0;
   }

   double equity = AccountInfoDouble(ACCOUNT_EQUITY);
   double riskMoney = equity * InpRiskPercent / 100.0;
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tickSize <= 0.0 || tickValue <= 0.0)
   {
      reason = "SKIP_SYMBOL_SPEC";
      return 0.0;
   }

   double lossPerLot = (slDistance / tickSize) * tickValue;
   if(lossPerLot <= 0.0)
   {
      reason = "SKIP_INVALID_LOSS_PER_LOT";
      return 0.0;
   }

   double rawLot = riskMoney / lossPerLot;
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot = MathMin(InpMaxLot, SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX));
   if(step <= 0.0 || minLot <= 0.0 || maxLot < minLot)
   {
      reason = "SKIP_INVALID_VOLUME";
      return 0.0;
   }

   double lot = MathFloor(rawLot / step) * step;
   if(lot + 1e-12 < minLot)
   {
      reason = "SKIP_BELOW_MIN_LOT";
      return 0.0;
   }
   if(lot > maxLot)
      lot = MathFloor(maxLot / step) * step;
   if(lot + 1e-12 < minLot)
   {
      reason = "SKIP_BELOW_MIN_LOT";
      return 0.0;
   }
   if(lot * lossPerLot > riskMoney + 1e-12)
   {
      reason = "SKIP_RISK_CAP";
      return 0.0;
   }
   return lot;
}

//+------------------------------------------------------------------+
void OpenTrade(int signal, double atr)
{
   if(signal == SIGNAL_NONE) return;

   double slDistance = atr * InpAtrSlMult;
   if(slDistance <= 0.0)
   {
      Print("[ATLAS-KESTREL] SKIP reason=SKIP_INVALID_SL");
      return;
   }

   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick))
   {
      Print("[ATLAS-KESTREL] SKIP reason=SKIP_NO_TICK");
      return;
   }

   double entry = 0.0;
   double sl = 0.0;
   double tp = 0.0;
   if(signal == SIGNAL_BUY)
   {
      entry = tick.ask;
      sl = entry - slDistance;
      tp = entry + slDistance * InpRewardRisk;
   }
   else
   {
      entry = tick.bid;
      sl = entry + slDistance;
      tp = entry - slDistance * InpRewardRisk;
   }

   string reason;
   double lot = LotByRisk(slDistance, reason);
   if(lot <= 0.0)
   {
      Print("[ATLAS-KESTREL] SKIP reason=", reason,
            " symbol=", _Symbol, " atr=", DoubleToString(atr, _Digits),
            " slDistance=", DoubleToString(slDistance, _Digits));
      return;
   }

   bool ok = (signal == SIGNAL_BUY)
             ? trade.Buy(lot, _Symbol, entry, sl, tp, InpTradeComment)
             : trade.Sell(lot, _Symbol, entry, sl, tp, InpTradeComment);
   if(!ok)
      Print("[ATLAS-KESTREL] ORDER_FAILED retcode=", trade.ResultRetcode(),
            " desc=", trade.ResultRetcodeDescription());
   else
      Print("[ATLAS-KESTREL] ENTRY signal=", (signal == SIGNAL_BUY ? "BUY" : "SELL"),
            " lot=", DoubleToString(lot, 2),
            " entry=", DoubleToString(entry, _Digits),
            " sl=", DoubleToString(sl, _Digits),
            " tp=", DoubleToString(tp, _Digits),
            " risk%=", InpRiskPercent, " magic=", InpMagic);
}

//+------------------------------------------------------------------+
void OnTick()
{
   datetime currentBar = iTime(_Symbol, (ENUM_TIMEFRAMES)InpTimeframe, 0);
   if(currentBar == lastBarTime)
      return;
   lastBarTime = currentBar;

   bool open = HasOpenPosition();
   if(open && !positionWasOpen)
      Print("[ATLAS-KESTREL] POSITION_OPEN magic=", InpMagic);
   if(!open && positionWasOpen)
      Print("[ATLAS-KESTREL] EXIT reason=SL/TP/broker (tanpa tambahan posisi)");
   positionWasOpen = open;

   if(open)
   {
      Print("[ATLAS-KESTREL] SKIP reason=POSITION_ALREADY_OPEN");
      return;
   }

   double atr[1];
   if(CopyBuffer(hAtr, 0, 1, 1, atr) != 1 || atr[0] <= 0.0)
   {
      Print("[ATLAS-KESTREL] SKIP reason=ATR_NOT_READY");
      return;
   }

   int signal = EmaSignal();
   if(signal == SIGNAL_NONE)
      return;

   OpenTrade(signal, atr[0]);
}
//+------------------------------------------------------------------+