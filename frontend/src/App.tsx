import type { ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AppShell, OnboardingShell } from './components/Layout';
import { ErrorBox, PageSkeleton } from './components/ui';
import { useSession } from './lib/session';
import { Admin } from './pages/Admin';
import { Alerts } from './pages/alerts/Alerts';
import { Assistant } from './pages/Assistant';
import { Login } from './pages/auth/Login';
import { Welcome } from './pages/auth/Welcome';
import { Home } from './pages/Home';
import { Interview } from './pages/interview/Interview';
import { Review } from './pages/interview/Review';
import { Locked } from './pages/Locked';
import { Markets } from './pages/markets/Markets';
import { Stock } from './pages/markets/Stock';
import { News } from './pages/News';
import { Preferences } from './pages/profile/Preferences';
import { Profile } from './pages/profile/Profile';
import { RecDetail } from './pages/recs/RecDetail';
import { Recommendations } from './pages/recs/Recommendations';
import { returnTo } from './lib/returnTo';

/** Signed-in users only; waits for the user and profile before rendering. */
function RequireAuth({ children }: { children: ReactNode }) {
  const { signedIn, loading, error } = useSession();
  const loc = useLocation();
  if (!signedIn) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (error) return <div className="page"><ErrorBox error={error} onRetry={() => location.reload()} /></div>;
  if (loading) return <div className="page"><PageSkeleton /></div>;
  return <>{children}</>;
}
/** Screens that only make sense with a confirmed profile. */
function RequireProfile({ name, children }: { name: string; children: ReactNode }) {
  const { profile } = useSession();
  return profile ? <>{children}</> : <Locked name={name} />;
}
export function App() {
  const { signedIn, profile } = useSession();
  const back = returnTo(useLocation().state);
  const onboardingRoutes = (
    <>
      <Route path="welcome" element={<Welcome />} />
      <Route path="interview" element={<Interview />} />
      <Route path="review" element={<Review />} />
    </>
  );
  return (
    <Routes>
      <Route path="login" element={signedIn ? <Navigate to={profile ? back ?? '/' : '/welcome'} replace /> : <Login />} />
      {!profile && (
        <Route element={<RequireAuth><OnboardingShell /></RequireAuth>}>
          {onboardingRoutes}
        </Route>
      )}
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        {profile && onboardingRoutes}
        <Route index element={<Home />} />
        <Route path="recommendations" element={<RequireProfile name="Recommendations"><Recommendations /></RequireProfile>} />
        <Route path="recommendations/:tab" element={<RequireProfile name="Recommendations"><Recommendations /></RequireProfile>} />
        <Route path="recommendations/stock/:symbol" element={<RequireProfile name="Recommendation"><RecDetail /></RequireProfile>} />
        <Route path="markets" element={<RequireProfile name="Markets"><Markets /></RequireProfile>} />
        <Route path="markets/:symbol/:tab?" element={<RequireProfile name="Stock"><Stock /></RequireProfile>} />
        <Route path="news/:tab?" element={<News />} />
        <Route path="assistant" element={<Assistant />} />
        <Route path="alerts/:tab?" element={<RequireProfile name="Alerts"><Alerts /></RequireProfile>} />
        <Route path="profile/:tab?" element={<Profile />} />
        <Route path="preferences" element={<Preferences />} />
        <Route path="admin/:tab?" element={<Admin />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
