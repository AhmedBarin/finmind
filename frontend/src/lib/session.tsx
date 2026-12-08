/** Signed-in user and active profile, plus sign-in/out helpers. */
import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, auth, onUnauthorized } from '../api/client';
import { api } from '../api/endpoints';
import { keys, useMe, useProfile } from '../api/hooks';
import type { Profile, User } from '../api/types';

interface Session {
  signedIn: boolean;
  loading: boolean;
  error: unknown;
  user: User | undefined;
  profile: Profile | null | undefined;
  isAdmin: boolean;
  signIn: (email: string, password: string, remember: boolean) => Promise<void>;
  signInWithToken: (accessToken: string, remember?: boolean) => Promise<Profile | null>;
  signOut: () => void;
  setUser: (u: User) => void;
  setProfile: (p: Profile) => void;
}
const Ctx = createContext<Session | null>(null);
export const useSession = () => {
  const s = useContext(Ctx);
  if (!s) throw new Error('useSession must be used inside <SessionProvider>');
  return s;
};
export const useOptionalUserId = () => useContext(Ctx)?.user?.id ?? 'anon';

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [signedIn, setSignedIn] = useState(() => !!auth.token);
  const me = useMe(signedIn);
  const profile = useProfile(signedIn);

  const signOut = useCallback(() => {
    auth.set(null);
    setSignedIn(false);
    qc.clear();
  }, [qc]);
  useEffect(() => onUnauthorized(signOut), [signOut]);

  const signInWithToken = useCallback(async (accessToken: string, remember = true) => {
    auth.set(accessToken, remember);
    qc.clear();
    try {
      const [, loadedProfile] = await Promise.all([
        qc.fetchQuery({ queryKey: keys.me, queryFn: api.auth.me }),
        qc.fetchQuery({
          queryKey: keys.profile,
          queryFn: async () => {
            try {
              return await api.investor.activeProfile();
            } catch (e) {
              if (e instanceof ApiError && e.status === 404) return null;
              throw e;
            }
          },
        }),
      ]);
      setSignedIn(true);
      return loadedProfile;
    } catch (err) {
      auth.set(null);
      setSignedIn(false);
      qc.clear();
      throw err;
    }
  }, [qc]);

  const signIn = useCallback(async (email: string, password: string, remember: boolean) => {
    const { access_token } = await api.auth.login(email, password);
    await signInWithToken(access_token, remember);
  }, [signInWithToken]);

  const setUser = useCallback((u: User) => {
    qc.setQueryData(keys.me, u);
  }, [qc]);

  const setProfile = useCallback((p: Profile) => {
    qc.setQueryData(keys.profile, p);
    void qc.invalidateQueries({ queryKey: keys.evaluations });
  }, [qc]);

  const value = useMemo<Session>(() => ({
    signedIn,
    loading: signedIn && (me.isPending || profile.isPending),
    error: me.error ?? profile.error,
    user: me.data,
    profile: profile.data,
    isAdmin: me.data?.role === 'admin',
    signIn, signInWithToken, signOut, setUser, setProfile,
  }), [signedIn, me.isPending, me.error, me.data, profile.isPending, profile.error, profile.data, signIn, signInWithToken, signOut, setUser, setProfile]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const initials = (u?: User) =>
  ((u?.full_name || u?.email || '?').split(/[\s@.]+/).filter(Boolean).map((w) => w[0]).join('').slice(0, 2)).toUpperCase();
export const firstName = (u?: User) => (u?.full_name ? u.full_name.split(/\s+/)[0] : u?.email.split('@')[0]) ?? '';
