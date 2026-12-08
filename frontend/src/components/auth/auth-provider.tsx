"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/lib/api";
import type { Organization, User } from "@/lib/types";

export interface Membership {
  organization_id: string;
  role: string;
}

interface AuthContextValue {
  user: User | null;
  memberships: Membership[];
  organizations: Organization[];
  selectedOrgId: string;
  setSelectedOrgId: (id: string) => void;
  currentRole: string | null;
  canWrite: boolean;
  canAdmin: boolean;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, displayName: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [selectedOrgId, setSelectedOrgId] = useState<string>("");
  const [loading, setLoading] = useState(true);

  const refreshSession = useCallback(async () => {
    try {
      const me = await api.getMe();
      setUser({
        id: me.id,
        email: me.email,
        display_name: me.display_name,
        is_active: me.is_active,
      });
      setMemberships(me.memberships || []);
      const orgs = await api.listOrganizations().catch(() => []);
      setOrganizations(orgs);
      if (orgs.length > 0) {
        setSelectedOrgId((prev) =>
          prev && orgs.some((o) => o.id === prev) ? prev : orgs[0].id
        );
      } else {
        setSelectedOrgId("");
      }
    } catch {
      setUser(null);
      setMemberships([]);
      setOrganizations([]);
      setSelectedOrgId("");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        return refreshSession();
      }
      return undefined;
    });
    return () => {
      active = false;
    };
  }, [refreshSession]);

  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
      setMemberships([]);
      setOrganizations([]);
      setSelectedOrgId("");
    };
    window.addEventListener("synthforge:unauthorized", onUnauthorized);
    return () => window.removeEventListener("synthforge:unauthorized", onUnauthorized);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      await api.login({ email, password });
      await refreshSession();
    },
    [refreshSession]
  );

  const register = useCallback(
    async (email: string, displayName: string, password: string) => {
      await api.register({ email, display_name: displayName, password });
      await api.login({ email, password });
      await refreshSession();
    },
    [refreshSession]
  );

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setMemberships([]);
      setOrganizations([]);
      setSelectedOrgId("");
    }
  }, []);

  const currentRole = useMemo(() => {
    if (!selectedOrgId) return memberships[0]?.role ?? null;
    return memberships.find((m) => m.organization_id === selectedOrgId)?.role ?? null;
  }, [memberships, selectedOrgId]);

  const canWrite = currentRole === "owner" || currentRole === "admin" || currentRole === "member";
  const canAdmin = currentRole === "owner" || currentRole === "admin";

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      memberships,
      organizations,
      selectedOrgId,
      setSelectedOrgId,
      currentRole,
      canWrite,
      canAdmin,
      loading,
      login,
      register,
      logout,
      refreshSession,
    }),
    [
      user,
      memberships,
      organizations,
      selectedOrgId,
      currentRole,
      canWrite,
      canAdmin,
      loading,
      login,
      register,
      logout,
      refreshSession,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
