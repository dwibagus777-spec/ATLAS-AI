//+------------------------------------------------------------------+
//| ATLAS_EMA_Trend_Pullback_v0.mq5                                   |
//| ATLAS EMA Trend Pullback v0 — Research Only                       |
//|                                                                  |
//| HIPOTESIS EKSPERIMEN. Bukan strategi tervalidasi dan bukan janji   |
//| profit. Hanya boleh berjalan di Strategy Tester MT5. OnInit menolak|
//| berjalan pada chart live/demo karena MQLInfoInteger(MQL_TESTER)    |
//| bukan 1.                                                         |
//+------------------------------------------------------------------+
#property copyright "ATLAS AI research"
#property version   "1.00"
#property description "ATLAS EMA Trend Pullback v0 — Research Only. Hipotesis eksperimen; bukan strategi tervalidasi dan bukan janji profit."
#property tester_only

#include <Trade\Trade.mqh>

#define ATLAS_TREND_PULLBACK_MAGIC 0x414C5441
#define ATLAS_TREND_PULLBACK_NAME "ATLAS EMA Trend Pullback v0 — Research Only"

input int    InpFastEMA      = 20;
input int    InpSlowEMA      = 50;
input int    InpRSIPeriod    = 14;
input int    InpATRPeriod    = 14;
input double InpRiskPercent  = 0.5;
input double InpSL_ATR_Mult  = 1.5;
input double InpTP_Risk_Mult = 2.0;

CTrade trade;
int g_fastHandle = INVALID_HANDLE;
int g_slowHandle = INVALID_HANDLE;
int g_rsiHandle  = INVALID_HANDLE;
int g_atrHandle  = INVALID_HANDLE;
datetime g_lastBarTime = 0;
datetime g_lastDataLog = 0;

enum ENUM_SIGNAL
  {
   SIGNAL_NONE = 0,
   SIGNAL_LONG = 1,
   SIGNAL_SHORT = -1
  };

//+------------------------------------------------------------------+
//| Pastikan EA hanya berjalan di Strategy Tester.                    |
//+------------------------------------------------------------------+
bool IsTesterAllowed()
  {
   if (MQLInfoInteger(MQL_TESTER) != 1)
     {
      Print("DITOLAK: ", ATLAS_TREND_PULLBACK_NAME,
            " hanya boleh berjalan di Strategy Tester (MQLInfoInteger(MQL_TESTER) != 1).");
      return false;
     }
   return true;
  }

//+------------------------------------------------------------------+
//| Inisialisasi indikator dan validasi input.                        |
//+------------------------------------------------------------------+
int OnInit()
  {
   if (!IsTesterAllowed())
      return INIT_FAILED;

   if (InpFastEMA < 2 || InpSlowEMA <= InpFastEMA)
     {
      Print("DITOLAK: input EMA tidak valid. Perlu fast >= 2 dan slow > fast.");
      return INIT_FAILED;
     }
   if (InpRSIPeriod < 2 || InpATRPeriod < 2)
     {
      Print("DITOLAK: periode RSI/ATR harus >= 2.");
      return INIT_FAILED;
     }
   if (InpRiskPercent <= 0.0 || InpRiskPercent > 0.5)
     {
      Print("DITOLAK: InpRiskPercent harus > 0 dan <= 0.5 (maksimum 0,5% per transaksi).");
      return INIT_FAILED;
     }
   if (InpSL_ATR_Mult <= 0.0 || InpTP_Risk_Mult <= 0.0)
     {
      Print("DITOLAK: rasio SL/TP harus lebih dari 0.");
      return INIT_FAILED;
     }

   trade.SetExpertMagicNumber(ATLAS_TREND_PULLBACK_MAGIC);
   trade.SetDeviationInPoints(20);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetAsyncMode(false);

   g_fastHandle = iMA(_Symbol, _Period, InpFastEMA, 0, MODE_EMA, PRICE_CLOSE);
   g_slowHandle = iMA(_Symbol, _Period, InpSlowEMA, 0, MODE_EMA, PRICE_CLOSE);
   g_rsiHandle  = iRSI(_Symbol, _Period, InpRSIPeriod, PRICE_CLOSE);
   g_atrHandle  = iATR(_Symbol, _Period, InpATRPeriod);

   if (g_fastHandle == INVALID_HANDLE || g_slowHandle == INVALID_HANDLE ||
       g_rsiHandle == INVALID_HANDLE || g_atrHandle == INVALID_HANDLE)
     {
      Print("DITOLAK: gagal membuat handle indikator.");
      return INIT_FAILED;
     }

   g_lastBarTime = iTime(_Symbol, _Period, 0);
   g_lastDataLog = 0;

   Print("START: ", ATLAS_TREND_PULLBACK_NAME,
         " symbol=", _Symbol, " timeframe=", EnumToString(_Period),
         " magic=", IntegerToString(ATLAS_TREND_PULLBACK_MAGIC),
         " risk=", DoubleToString(InpRiskPercent, 3), "%",
         " SL=", DoubleToString(InpSL_ATR_Mult, 3), "x ATR",
         " TP=", DoubleToString(InpTP_Risk_Mult, 3), "x risiko.",
         " HIPOTESIS EKSPERIMEN — bukan janji profit.");
   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+
//| Bersihkan handle indikator.                                      |
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if (g_fastHandle != INVALID_HANDLE)
      IndicatorRelease(g_fastHandle);
   if (g_slowHandle != INVALID_HANDLE)
      IndicatorRelease(g_slowHandle);
   if (g_rsiHandle != INVALID_HANDLE)
      IndicatorRelease(g_rsiHandle);
   if (g_atrHandle != INVALID_HANDLE)
      IndicatorRelease(g_atrHandle);
  }

//+------------------------------------------------------------------+
//| Baca satu nilai indikator pada candle yang sudah tertutup (shift 1).|
//+------------------------------------------------------------------+
bool ClosedBuffer(const int handle, double &value)
  {
   double buf[];
   ArraySetAsSeries(buf, true);
   if (CopyBuffer(handle, 0, 1, 1, buf) != 1)
      return false;
   value = buf[0];
   return true;
  }

//+------------------------------------------------------------------+
//| Cek posisi milik EA ini pada simbol ini.                          |
//+------------------------------------------------------------------+
int OurPositionTicket()
  {
   for (int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if (ticket == 0)
         continue;
      if (PositionGetString(POSITION_SYMBOL) != _Symbol)
         continue;
      if (PositionGetInteger(POSITION_MAGIC) != ATLAS_TREND_PULLBACK_MAGIC)
         continue;
      return (int)ticket;
     }
   return 0;
  }

//+------------------------------------------------------------------+
//| Volume berdasarkan risiko 0,5% equity, jarak SL, dan spesifikasi  |
//| simbol. Dibulatkan ke bawah sesuai volume step. Jika min lot      |
//| melebihi batas risiko, kembalikan 0 dan alasan.                   |
//+------------------------------------------------------------------+
double CalculateVolume(const double equity, const double sl_distance, string &reason)
  {
   reason = "";
   if (equity <= 0.0)
     {
      reason = "Equity tidak valid.";
      return 0.0;
     }

   double tick_size = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tick_value = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   if (tick_size <= 0.0 || tick_value <= 0.0)
     {
      reason = "Tick size/value simbol tidak valid.";
      return 0.0;
     }

   double risk_money = equity * InpRiskPercent / 100.0;
   double loss_per_lot = (sl_distance / tick_size) * tick_value;
   if (loss_per_lot <= 0.0)
     {
      reason = "Kerugian per lot tidak valid.";
      return 0.0;
     }

   double raw_volume = risk_money / loss_per_lot;
   double min_lot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double max_lot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if (step <= 0.0)
     {
      reason = "Volume step simbol tidak valid.";
      return 0.0;
     }

   double volume = MathFloor((raw_volume / step) + 1e-9) * step;
   volume = NormalizeDouble(volume, 8);

   if (volume < min_lot - 1e-12)
     {
      reason = "Minimum lot melebihi batas risiko 0,5% equity; transaksi dilewati.";
      return 0.0;
     }
   if (volume > max_lot + 1e-12)
     {
      volume = max_lot;
      reason = "Volume dibatasi maksimum broker; risiko tetap <= batas 0,5%.";
     }
   return volume;
  }

//+------------------------------------------------------------------+
//| Buka posisi satu arah. SL/TP dipasang dan dieksekusi broker/      |
//| Strategy Tester; EA tidak menambah posisi.                        |
//+------------------------------------------------------------------+
bool OpenPosition(const ENUM_SIGNAL signal)
  {
   if (OurPositionTicket() != 0)
     {
      Print("SKIP: posisi strategi ini sudah ada pada ", _Symbol,
            " (satu posisi maksimum, tanpa averaging/grid/recovery).");
      return false;
     }

   double atr = 0.0;
   if (!ClosedBuffer(g_atrHandle, atr) || atr <= 0.0)
     {
      Print("SKIP: ATR candle tertutup tidak valid.");
      return false;
     }

   double equity = AccountInfoDouble(ACCOUNT_EQUITY);
   if (equity <= 0.0)
     {
      Print("SKIP: equity saat order tidak valid.");
      return false;
     }

   double entry = (signal == SIGNAL_LONG)
                  ? SymbolInfoDouble(_Symbol, SYMBOL_ASK)
                  : SymbolInfoDouble(_Symbol, SYMBOL_BID);
   if (entry <= 0.0)
     {
      Print("SKIP: harga entry simbol tidak valid.");
      return false;
     }

   double sl_distance = InpSL_ATR_Mult * atr;
   double tp_distance = sl_distance * InpTP_Risk_Mult;
   int digits = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   double sl = NormalizeDouble(signal == SIGNAL_LONG ? entry - sl_distance : entry + sl_distance, digits);
   double tp = NormalizeDouble(signal == SIGNAL_LONG ? entry + tp_distance : entry - tp_distance, digits);

   long stops_points = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL);
   double min_stop = (double)stops_points * SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   if (min_stop > 0.0 && (sl_distance < min_stop || tp_distance < min_stop))
     {
      Print("SKIP: SL/TP terlalu dekat dengan stop level broker (min ",
            DoubleToString(min_stop, digits), ", SL ",
            DoubleToString(sl_distance, digits), ", TP ",
            DoubleToString(tp_distance, digits), ").");
      return false;
     }

   string volume_reason = "";
   double volume = CalculateVolume(equity, sl_distance, volume_reason);
   if (volume <= 0.0)
     {
      Print("SKIP: ", volume_reason);
      return false;
     }

   bool ok = (signal == SIGNAL_LONG)
             ? trade.Buy(volume, _Symbol, 0.0, sl, tp, ATLAS_TREND_PULLBACK_NAME)
             : trade.Sell(volume, _Symbol, 0.0, sl, tp, ATLAS_TREND_PULLBACK_NAME);

   if (!ok)
     {
      Print("ORDER GAGAL: ", (signal == SIGNAL_LONG ? "LONG" : "SHORT"),
            " retcode=", IntegerToString(trade.ResultRetcode()),
            " alasan=", trade.ResultRetcodeDescription(),
            " volume=", DoubleToString(volume, 2),
            " SL=", DoubleToString(sl, digits),
            " TP=", DoubleToString(tp, digits));
      return false;
     }

   Print("ENTRY ", (signal == SIGNAL_LONG ? "LONG" : "SHORT"),
         " ticket=", IntegerToString(trade.ResultOrder()),
         " deal=", IntegerToString(trade.ResultDeal()),
         " volume=", DoubleToString(trade.ResultVolume(), 2),
         " fill=", DoubleToString(trade.ResultPrice(), digits),
         " SL=", DoubleToString(sl, digits),
         " TP=", DoubleToString(tp, digits),
         " magic=", IntegerToString(ATLAS_TREND_PULLBACK_MAGIC));
   return true;
  }

//+------------------------------------------------------------------+
//| Tutup posisi milik EA; dipakai untuk sinyal berlawanan.           |
//+------------------------------------------------------------------+
bool CloseOurPosition(const int ticket, const string reason)
  {
   if (ticket <= 0)
      return false;
   if (!trade.PositionClose(ticket))
     {
      Print("CLOSE GAGAL: ticket=", ticket,
            " alasan=", trade.ResultRetcodeDescription(),
            " retcode=", IntegerToString(trade.ResultRetcode()));
      return false;
     }
   Print("CLOSE: ticket=", ticket, " sebab=", reason,
         " magic=", IntegerToString(ATLAS_TREND_PULLBACK_MAGIC));
   return true;
  }

//+------------------------------------------------------------------+
//| Evaluasi satu kali saat candle baru dimulai, memakai candle      |
//| sebelumnya (shift 1) yang sudah tertutup.                         |
//+------------------------------------------------------------------+
void EvaluateOnNewBar()
  {
   double ema_fast, ema_slow, rsi, close_price, high_price, low_price;
   if (!ClosedBuffer(g_fastHandle, ema_fast) ||
       !ClosedBuffer(g_slowHandle, ema_slow) ||
       !ClosedBuffer(g_rsiHandle, rsi))
     {
      Print("SKIP: indikator candle tertutup tidak dapat dibaca.");
      return;
     }

   close_price = iClose(_Symbol, _Period, 1);
   high_price  = iHigh(_Symbol, _Period, 1);
   low_price   = iLow(_Symbol, _Period, 1);
   if (close_price <= 0.0 || high_price <= 0.0 || low_price <= 0.0)
     {
      Print("SKIP: harga candle tertutup tidak valid.");
      return;
     }

   bool long_signal = (ema_fast > ema_slow) &&
                      (low_price <= ema_fast) &&
                      (close_price > ema_fast) &&
                      (rsi >= 50.0 && rsi <= 70.0);
   bool short_signal = (ema_fast < ema_slow) &&
                       (high_price >= ema_fast) &&
                       (close_price < ema_fast) &&
                       (rsi >= 30.0 && rsi <= 50.0);

   int position = OurPositionTicket();

   if (position > 0)
     {
      if (long_signal && short_signal)
        {
         Print("SKIP: sinyal long dan short bersamaan; evaluasi dibatalkan.");
         return;
        }

      if (long_signal && PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_SELL)
        {
         if (CloseOurPosition(position, "sinyal long berlawanan") &&
             OpenPosition(SIGNAL_LONG))
            return;
         return;
        }

      if (short_signal && PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY)
        {
         if (CloseOurPosition(position, "sinyal short berlawanan") &&
             OpenPosition(SIGNAL_SHORT))
            return;
         return;
        }

      // Posisi tetap; tidak menambah posisi.
      return;
     }

   if (long_signal)
     {
      OpenPosition(SIGNAL_LONG);
      return;
     }
   if (short_signal)
     {
      OpenPosition(SIGNAL_SHORT);
      return;
     }
  }

//+------------------------------------------------------------------+
//| Tick: evaluasi sekali per candle baru.                            |
//+------------------------------------------------------------------+
void OnTick()
  {
   if (!IsTesterAllowed())
      return;

   datetime current = iTime(_Symbol, _Period, 0);
   if (current == 0)
     {
      if (TimeCurrent() - g_lastDataLog > 60)
        {
         Print("SKIP: data candle belum tersedia.");
         g_lastDataLog = TimeCurrent();
        }
      return;
     }
   if (current == g_lastBarTime)
      return;

   g_lastBarTime = current;
   EvaluateOnNewBar();
  }

//+------------------------------------------------------------------+
//| Log deal entry/exit dari Strategy Tester.                         |
//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
  {
   if (!IsTesterAllowed())
      return;
   if (trans.type != TRADE_TRANSACTION_DEAL_ADD)
      return;

   ulong deal = trans.deal;
   if (deal == 0)
      return;
   if (!HistoryDealSelect(deal))
      return;

   if (HistoryDealGetString(deal, DEAL_SYMBOL) != _Symbol)
      return;
   if (HistoryDealGetInteger(deal, DEAL_MAGIC) != ATLAS_TREND_PULLBACK_MAGIC)
      return;

   long entry = HistoryDealGetInteger(deal, DEAL_ENTRY);
   long reason = HistoryDealGetInteger(deal, DEAL_REASON);
   double price = HistoryDealGetDouble(deal, DEAL_PRICE);
   double volume = HistoryDealGetDouble(deal, DEAL_VOLUME);

   if (entry == DEAL_ENTRY_IN)
      Print("DEAL ENTRY: ticket=", IntegerToString((long)trans.deal),
            " type=", IntegerToString((int)HistoryDealGetInteger(deal, DEAL_TYPE)),
            " price=", DoubleToString(price, (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS)),
            " volume=", DoubleToString(volume, 2),
            " magic=", IntegerToString(ATLAS_TREND_PULLBACK_MAGIC));
   else if (entry == DEAL_ENTRY_OUT || entry == DEAL_ENTRY_OUT_BY)
      Print("DEAL EXIT: ticket=", IntegerToString((long)trans.deal),
            " entry=", IntegerToString((int)entry),
            " reason=", IntegerToString((int)reason),
            " price=", DoubleToString(price, (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS)),
            " volume=", DoubleToString(volume, 2),
            " magic=", IntegerToString(ATLAS_TREND_PULLBACK_MAGIC));
  }
