import { useEffect, useState } from "react";

type MeResponse = {
  user_id: string;
  leadership_eligible: boolean;
};

export function useAppUser(fallbackUserId = import.meta.env.VITE_USER_ID ?? "dev-user") {
  const [userId, setUserId] = useState(fallbackUserId);
  const [leadershipEligible, setLeadershipEligible] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/me")
      .then((response) => (response.ok ? response.json() : null))
      .then((body: MeResponse | null) => {
        if (cancelled || !body?.user_id) {
          return;
        }
        setUserId(body.user_id);
        setLeadershipEligible(body.leadership_eligible);
      })
      .catch(() => {
        if (!cancelled) {
          setLeadershipEligible(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [fallbackUserId]);

  return { userId, leadershipEligible };
}
