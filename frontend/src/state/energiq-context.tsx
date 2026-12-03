"use client"

// Session and data state for the whole app.
//
// Multi-tab behaviour: all tabs of one browser profile share the same HttpOnly cookies, so they
// always represent the same signed-in account. Previously each tab kept its own in-memory copy
// of the user, so after signing in as someone else in another tab, an older tab kept showing the
// previous role's interface until it was refreshed. Now every login/logout/restore is broadcast
// to the other tabs (BroadcastChannel) and each tab re-validates the session with the server
// when it becomes visible again, so all tabs follow the account the cookies really belong to.

import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react"
import { api, SESSION_EXPIRED_EVENT } from "@/lib/api"
import { Building, MeResponse, User } from "@/lib/types"

export type BuildingInput = { name: string; city: string; provider: string; customer_id: string }
export type BuildingUpdate = Partial<BuildingInput> & { status?: "ACTIVE" | "INACTIVE" }

type EnergiqContextValue = {
  ready: boolean
  user: User | null
  buildings: Building[]
  activeBuilding: Building | undefined
  selectedBuildingId: string
  sessionNotice: string
  clearSessionNotice: () => void
  selectBuilding: (id: string) => void
  login: (email: string, password: string) => Promise<User>
  register: (name: string, email: string, password: string) => Promise<User>
  acceptSession: (data: MeResponse) => void
  addBuilding: (input: BuildingInput) => Promise<Building>
  updateBuilding: (id: number, input: BuildingUpdate) => Promise<void>
  deleteBuilding: (id: number) => Promise<void>
  uploadBill: (id: number, file: File) => Promise<string>
  updateProfile: (name: string) => Promise<void>
  changePassword: (current: string, next: string, confirm: string) => Promise<string>
  deactivateAccount: (data: { password: string; reason?: string; rating?: number; additional_feedback?: string }) => Promise<string>
  logout: () => Promise<void>
  refresh: () => Promise<void>
}

const EnergiqContext = createContext<EnergiqContextValue | null>(null)
const CHANNEL = "energiq-auth"
const SELECTED_KEY = "energiq:selected-building"

export function EnergiqProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false)
  const [user, setUser] = useState<User | null>(null)
  const [buildings, setBuildings] = useState<Building[]>([])
  const [selectedBuildingId, setSelectedBuildingId] = useState("")
  const [sessionNotice, setSessionNotice] = useState("")
  const channel = useRef<BroadcastChannel | null>(null)
  const userRef = useRef<User | null>(null)
  userRef.current = user

  const clear = useCallback(() => {
    setUser(null)
    setBuildings([])
    setSelectedBuildingId("")
  }, [])

  const applyBuildings = useCallback((next: Building[]) => {
    setBuildings(next)
    setSelectedBuildingId((old) => {
      let remembered = old
      if (!remembered) {
        try { remembered = sessionStorage.getItem(SELECTED_KEY) || "" } catch { /* storage unavailable */ }
      }
      return next.some((b) => String(b.id) === remembered) ? remembered : next[0] ? String(next[0].id) : ""
    })
  }, [])

  const acceptSession = useCallback((data: MeResponse) => {
    setSessionNotice("")
    setUser(data.user)
    applyBuildings(data.buildings)
  }, [applyBuildings])

  const announce = useCallback((type: "login" | "logout") => {
    try { channel.current?.postMessage({ type }) } catch { /* channel closed */ }
  }, [])

  const refresh = useCallback(async () => {
    try {
      acceptSession(await api<MeResponse>("/auth/me"))
    } catch (error) {
      const status = (error as { status?: number }).status
      if (status === 401 || status === 403) clear()
      else throw error
    }
  }, [acceptSession, clear])

  // Initial session restoration (cookies survive page reloads).
  useEffect(() => {
    refresh().catch(() => undefined).finally(() => setReady(true))
  }, [refresh])

  // Cross-tab synchronisation and re-validation when a tab becomes visible.
  useEffect(() => {
    if (typeof BroadcastChannel !== "undefined") {
      channel.current = new BroadcastChannel(CHANNEL)
      channel.current.onmessage = () => { refresh().catch(() => undefined) }
    }
    let last = 0
    const onVisible = () => {
      if (document.visibilityState !== "visible" || Date.now() - last < 3000) return
      last = Date.now()
      if (userRef.current) refresh().catch(() => undefined)
    }
    const onExpired = () => {
      if (userRef.current) setSessionNotice("Your session has ended. Please sign in again.")
      clear()
    }
    document.addEventListener("visibilitychange", onVisible)
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired)
    return () => {
      channel.current?.close()
      document.removeEventListener("visibilitychange", onVisible)
      window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired)
    }
  }, [refresh, clear])

  const selectBuilding = useCallback((id: string) => {
    setSelectedBuildingId(id)
    try { sessionStorage.setItem(SELECTED_KEY, id) } catch { /* storage unavailable */ }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const data = await api<MeResponse>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) })
    acceptSession(data)
    announce("login")
    return data.user
  }, [acceptSession, announce])

  const register = useCallback(async (name: string, email: string, password: string) => {
    const data = await api<MeResponse>("/auth/register", { method: "POST", body: JSON.stringify({ full_name: name, email, password }) })
    acceptSession(data)
    announce("login")
    return data.user
  }, [acceptSession, announce])

  const reloadBuildings = useCallback(async () => {
    applyBuildings(await api<Building[]>("/buildings"))
  }, [applyBuildings])

  const addBuilding = useCallback(async (input: BuildingInput) => {
    const building = await api<Building>("/buildings", { method: "POST", body: JSON.stringify({ building_name: input.name, customer_id: input.customer_id, provider: input.provider, city: input.city }) })
    await reloadBuildings()
    selectBuilding(String(building.id))
    return building
  }, [reloadBuildings, selectBuilding])

  const updateBuilding = useCallback(async (id: number, input: BuildingUpdate) => {
    const body: Record<string, string> = {}
    if (input.name !== undefined) body.building_name = input.name
    if (input.customer_id !== undefined) body.customer_id = input.customer_id
    if (input.provider !== undefined) body.provider = input.provider
    if (input.city !== undefined) body.city = input.city
    if (input.status !== undefined) body.status = input.status
    await api(`/buildings/${id}`, { method: "PATCH", body: JSON.stringify(body) })
    await reloadBuildings()
  }, [reloadBuildings])

  const deleteBuilding = useCallback(async (id: number) => {
    await api(`/buildings/${id}`, { method: "DELETE" })
    await reloadBuildings()
  }, [reloadBuildings])

  const uploadBill = useCallback(async (id: number, file: File) => {
    const form = new FormData()
    form.append("file", file)
    const result = await api<{ message: string }>(`/buildings/${id}/upload-bill`, { method: "POST", body: form })
    await reloadBuildings()
    return result.message
  }, [reloadBuildings])

  const updateProfile = useCallback(async (name: string) => {
    const updated = await api<User>("/users/me", { method: "PATCH", body: JSON.stringify({ full_name: name }) })
    setUser(updated)
  }, [])

  const changePassword = useCallback(async (current: string, next: string, confirm: string) => {
    const result = await api<{ message: string }>("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: current, new_password: next, confirm_password: confirm }) })
    clear()
    announce("logout")
    return result.message
  }, [clear, announce])

  const deactivateAccount = useCallback(async (data: { password: string; reason?: string; rating?: number; additional_feedback?: string }) => {
    const result = await api<{ message: string }>("/auth/deactivate", { method: "POST", body: JSON.stringify(data) })
    clear()
    announce("logout")
    return result.message
  }, [clear, announce])

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" })
    } finally {
      clear()
      announce("logout")
    }
  }, [clear, announce])

  const activeBuilding = buildings.find((b) => String(b.id) === selectedBuildingId) || buildings[0]

  const value = useMemo<EnergiqContextValue>(() => ({
    ready, user, buildings, activeBuilding, selectedBuildingId: activeBuilding ? String(activeBuilding.id) : "",
    sessionNotice, clearSessionNotice: () => setSessionNotice(""), selectBuilding, login, register, acceptSession,
    addBuilding, updateBuilding, deleteBuilding, uploadBill, updateProfile, changePassword,
    deactivateAccount, logout, refresh,
  }), [ready, user, buildings, activeBuilding, sessionNotice, selectBuilding, login, register, acceptSession, addBuilding,
    updateBuilding, deleteBuilding, uploadBill, updateProfile, changePassword, deactivateAccount, logout, refresh])

  return <EnergiqContext.Provider value={value}>{children}</EnergiqContext.Provider>
}

export function useEnergiq() {
  const value = useContext(EnergiqContext)
  if (!value) throw new Error("EnergiQ context is unavailable")
  return value
}
