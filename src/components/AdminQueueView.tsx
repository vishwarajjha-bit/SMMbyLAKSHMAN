import React, { useState } from 'react';
import { Check, Copy, RotateCcw, Clock } from 'lucide-react';
import type { OrderStatus, SimulatedDeposit, SimulatedOrder } from '../types/bot';
import { formatCoins, formatInr } from '../utils/botEngine';

interface AdminQueueViewProps {
  coinName: string;
  orders: SimulatedOrder[];
  deposits: SimulatedDeposit[];
  onUpdateOrderStatus: (orderId: string, status: OrderStatus) => void;
  onGoToSimulator: () => void;
}

export function AdminQueueView({
  coinName,
  orders,
  deposits,
  onUpdateOrderStatus,
  onGoToSimulator,
}: AdminQueueViewProps) {
  const [statusFilter, setStatusFilter] = useState<'all' | OrderStatus>('all');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const pendingCount = orders.filter((o) => o.status === 'pending' || o.status === 'processing').length;
  const completedOrders = orders.filter((o) => o.status === 'completed');
  const completedRevenue = completedOrders.reduce((s, o) => s + o.chargedAmount, 0);
  const completedProfit = completedOrders.reduce((s, o) => s + o.profit, 0);
  const totalUpiDeposits = deposits
    .filter((d) => d.status === 'success')
    .reduce((s, d) => s + d.amount, 0);

  const filteredOrders = orders.filter((o) =>
    statusFilter === 'all' ? true : o.status === statusFilter,
  );

  const copyOrderSummary = (order: SimulatedOrder) => {
    const text = `SMMVault #${order.serviceId} | Qty: ${order.quantity} | Link: ${order.link}`;
    navigator.clipboard?.writeText(text).catch(() => {});
    setCopiedId(order.id);
    setTimeout(() => setCopiedId((prev) => (prev === order.id ? null : prev)), 1500);
  };

  return (
    <div className="space-y-6">
      {/* KPI Strip — Single Elevation with Hairline Dividers */}
      <section className="bg-white border border-slate-200 rounded-xl grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-slate-200">
        <div className="p-5">
          <div className="text-xs font-medium text-slate-500">Pending Manual Queue</div>
          <div className="text-2xl font-bold text-slate-900 font-mono tabular-nums mt-1">
            {pendingCount}
          </div>
          <div className="text-xs text-slate-500 mt-1">Awaiting SMMVault fulfillment</div>
        </div>
        <div className="p-5">
          <div className="text-xs font-medium text-slate-500">Completed Revenue</div>
          <div className="text-2xl font-bold text-slate-900 font-mono tabular-nums mt-1">
            {formatInr(completedRevenue)}
          </div>
          <div className="text-xs text-slate-500 mt-1">{completedOrders.length} orders fulfilled</div>
        </div>
        <div className="p-5">
          <div className="text-xs font-medium text-slate-500">Net Admin Profit</div>
          <div className="text-2xl font-bold text-emerald-700 font-mono tabular-nums mt-1">
            {formatInr(completedProfit)}
          </div>
          <div className="text-xs text-slate-500 mt-1">0% FamGateway UPI fee</div>
        </div>
        <div className="p-5">
          <div className="text-xs font-medium text-slate-500">FamGateway UPI Collected</div>
          <div className="text-2xl font-bold text-slate-900 font-mono tabular-nums mt-1">
            {formatInr(totalUpiDeposits)}
          </div>
          <div className="text-xs text-slate-500 mt-1">{deposits.length} deposit sessions</div>
        </div>
      </section>

      {/* Manual Fulfillment Queue Table */}
      <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Manual Fulfillment Queue (No Auto-Execution)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Fulfill each order on smmvault.in using the Service ID &amp; Link, then mark Completed or Refund to notify the Telegram user.
            </p>
          </div>
          <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg self-start sm:self-auto">
            {(['all', 'pending', 'processing', 'completed', 'refunded'] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={`px-3 py-1.5 text-xs font-medium rounded-md capitalize transition-colors cursor-pointer whitespace-nowrap ${
                  statusFilter === st
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Order</th>
                <th className="py-3 px-4">Service &amp; Customer Link</th>
                <th className="py-3 px-4 text-right">Qty</th>
                <th className="py-3 px-4 text-right">Paid / Cost / Profit</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Admin Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {filteredOrders.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center space-y-3">
                    <p className="text-sm text-slate-500">
                      No orders in this status yet. Place a test order inside the Live Simulator.
                    </p>
                    <button
                      type="button"
                      onClick={onGoToSimulator}
                      className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold cursor-pointer"
                    >
                      Open Live Simulator
                    </button>
                  </td>
                </tr>
              ) : (
                filteredOrders.map((order) => {
                  const isClosed = order.status === 'completed' || order.status === 'refunded';
                  return (
                    <tr key={order.id} className="hover:bg-slate-50/70 transition-colors">
                      <td className="py-3 px-4 whitespace-nowrap">
                        <div className="font-mono text-xs font-semibold text-slate-900">{order.id}</div>
                        <div className="text-xs text-slate-500">{order.userName}</div>
                      </td>
                      <td className="py-3 px-4 max-w-xs">
                        <div className="font-medium text-slate-900 truncate">
                          #{order.serviceId} · {order.serviceName}
                        </div>
                        <div className="flex items-center gap-2 mt-0.5">
                          <span className="font-mono text-xs text-slate-500 truncate">{order.link}</span>
                          <button
                            type="button"
                            onClick={() => copyOrderSummary(order)}
                            aria-label={`Copy details for order ${order.id}`}
                            className="text-xs text-blue-600 hover:text-blue-800 inline-flex items-center gap-1 cursor-pointer shrink-0"
                          >
                            <Copy className="w-3 h-3" aria-hidden="true" />
                            <span>{copiedId === order.id ? 'Copied' : 'Copy'}</span>
                          </button>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-xs tabular-nums text-slate-800 whitespace-nowrap">
                        {order.quantity.toLocaleString('en-IN')}
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-xs tabular-nums whitespace-nowrap">
                        <div className="text-slate-900 font-semibold">
                          {formatCoins(order.chargedCoins, coinName)}{' '}
                          <span className="text-slate-400 font-normal">(≈ {formatInr(order.chargedAmount)})</span>
                        </div>
                        <div className="text-slate-500">
                          Cost {formatInr(order.providerCost)} ·{' '}
                          <span className="text-emerald-700 font-medium">+{formatInr(order.profit)}</span>
                        </div>
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap text-xs font-medium">
                        {order.status === 'pending' && (
                          <span className="text-amber-700 inline-flex items-center gap-1">
                            <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                            Waiting ({order.waitingPeriod})
                          </span>
                        )}
                        {order.status === 'processing' && (
                          <span className="text-blue-700">Processing</span>
                        )}
                        {order.status === 'completed' && (
                          <span className="text-emerald-700 inline-flex items-center gap-1">
                            <Check className="w-3.5 h-3.5" aria-hidden="true" />
                            Completed
                          </span>
                        )}
                        {order.status === 'refunded' && (
                          <span className="text-rose-700 inline-flex items-center gap-1">
                            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                            Refunded
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        {isClosed ? (
                          <span className="text-xs text-slate-400">Closed</span>
                        ) : (
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => onUpdateOrderStatus(order.id, 'completed')}
                              className="px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold cursor-pointer"
                            >
                              Mark Completed
                            </button>
                            <button
                              type="button"
                              onClick={() => onUpdateOrderStatus(order.id, 'refunded')}
                              className="px-2.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold cursor-pointer"
                            >
                              Cancel &amp; Refund
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* FamGateway UPI Deposits Log */}
      <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="p-4 border-b border-slate-200">
          <h3 className="text-sm font-semibold text-slate-900">FamGateway Automated UPI Deposits</h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Direct non-custodial settlements verified via /api/checkout-status.php.
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-2.5 px-4">Session ID</th>
                <th className="py-2.5 px-4">Customer</th>
                <th className="py-2.5 px-4">Bank UTR</th>
                <th className="py-2.5 px-4 text-right">Paid (INR) &amp; {coinName}</th>
                <th className="py-2.5 px-4">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {deposits.map((dep) => (
                <tr key={dep.orderId}>
                  <td className="py-2.5 px-4 font-mono text-slate-900">{dep.orderId}</td>
                  <td className="py-2.5 px-4 text-slate-700">{dep.userName}</td>
                  <td className="py-2.5 px-4 font-mono text-slate-600">{dep.utr}</td>
                  <td className="py-2.5 px-4 text-right font-mono font-semibold text-emerald-700 tabular-nums">
                    +{formatCoins(dep.coinsCredited, coinName)}{' '}
                    <span className="text-slate-500 font-normal">({formatInr(dep.amount)})</span>
                  </td>
                  <td className="py-2.5 px-4 font-medium text-emerald-700 capitalize">{dep.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Log Channel Live Feed Preview */}
      <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="p-4 border-b border-slate-200">
          <h3 className="text-sm font-semibold text-slate-900">
            Log Channel Live Preview (Full Audit Trail)
          </h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Every new user, QR session, verified UPI receipt, manual order, refund, admin change &amp; memory revive streams into your configured Telegram Log Channel.
          </p>
        </div>
        <div className="p-4 bg-[#0E1621] space-y-2.5">
          {orders.slice(0, 3).map((order) => {
            const tag =
              order.status === 'completed'
                ? '#ORDER_COMPLETED'
                : order.status === 'refunded'
                  ? '#ORDER_REFUNDED'
                  : '#NEW_MANUAL_ORDER';
            return (
              <div
                key={`log-${order.id}`}
                className="bg-[#182533] border border-sky-400/25 rounded-lg px-3.5 py-2.5 text-xs text-slate-200 font-mono space-y-1"
              >
                <div className="flex items-center justify-between gap-2 text-sky-300 font-semibold">
                  <span>{tag} · {order.id}</span>
                  <span className="text-slate-400 font-normal">{order.createdAt} IST</span>
                </div>
                <div className="text-slate-300">
                  Customer: {order.userName} (#id{order.userId}) · Service #{order.serviceId}
                </div>
                <div className="text-slate-400 truncate">Link: {order.link}</div>
                <div className="text-emerald-300 tabular-nums">
                  Qty: {order.quantity.toLocaleString('en-IN')} · Paid: {formatCoins(order.chargedCoins, coinName)} · Cost: {formatInr(order.providerCost)} · Profit: +{formatInr(order.profit)}
                </div>
              </div>
            );
          })}
          {deposits.slice(0, 2).map((dep) => (
            <div
              key={`log-dep-${dep.orderId}`}
              className="bg-[#182533] border border-emerald-400/25 rounded-lg px-3.5 py-2.5 text-xs text-slate-200 font-mono space-y-1"
            >
              <div className="flex items-center justify-between gap-2 text-emerald-300 font-semibold">
                <span>#UPI_DEPOSIT_VERIFIED · {dep.orderId}</span>
                <span className="text-slate-400 font-normal">PNG Receipt Attached</span>
              </div>
              <div className="text-slate-300 tabular-nums">
                Customer: {dep.userName} (#id{dep.userId}) · +{formatCoins(dep.coinsCredited, coinName)} ({formatInr(dep.amount)}) · UTR: {dep.utr}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
