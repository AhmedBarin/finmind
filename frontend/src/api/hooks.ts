/** TanStack Query hooks: one cache per resource, shared by every screen. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError } from './client';
import { api } from './endpoints';
import type { Evaluation } from './types';
import { symbolOf } from '../lib/format';

export const keys = {
  me: ['me'] as const,
  profile: ['profile'] as const,
  market: ['market'] as const,
  evaluations: ['evaluations'] as const,
  alerts: ['alerts'] as const,
  rules: ['rules'] as const,
};

export const useMe = (enabled = true) => useQuery({ queryKey: keys.me, queryFn: api.auth.me, enabled, staleTime: Infinity });

/** Active confirmed profile, or null when the user hasn't confirmed one yet. */
export const useProfile = (enabled = true) =>
  useQuery({
    queryKey: keys.profile,
    enabled,
    staleTime: Infinity,
    queryFn: async () => {
      try {
        return await api.investor.activeProfile();
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });

export const useMarket = () => useQuery({ queryKey: keys.market, queryFn: api.market.overview, staleTime: 60_000 });

/** Batch evaluation of the universe for the active profile, keyed by symbol. */
export const useEvaluations = (enabled: boolean) =>
  useQuery({
    queryKey: keys.evaluations,
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async () => {
      const res = await api.recs.batch();
      const map: Record<string, Evaluation> = {};
      for (const e of res.evaluations) map[symbolOf(e.result.ticker)] = e;
      return map;
    },
  });

export const useAlerts = (enabled: boolean) =>
  useQuery({ queryKey: keys.alerts, queryFn: api.monitoring.alerts, enabled, staleTime: 30_000 });
export const useRules = (enabled: boolean) =>
  useQuery({ queryKey: keys.rules, queryFn: api.monitoring.rules, enabled, staleTime: 30_000 });

export function useAckAlert() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      try {
        await api.monitoring.ack(id);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e; // already acknowledged
      }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.alerts }),
  });
}
