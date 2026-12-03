"use client"

import { ReactNode, useEffect, useState } from "react"
import { Bell, ChevronDown, ChevronRight, CircleHelp, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Settings, ShieldCheck, User, X } from "lucide-react"
import { Link, Navigate, useLocation, useNavigate } from "@/lib/router"
import { Notifications } from "@/components/layout/Notifications"
import { adminNav, userNav } from "@/components/layout/nav-config"
import { BuildingSelect } from "@/components/ui/BuildingSelect"
import { Logo } from "@/components/ui/Logo"
import { LogoutDialog } from "@/components/ui/Modal"
import { Avatar } from "@/components/ui/common"
import { initials } from "@/lib/format"
import { useEnergiq } from "@/state/energiq-context"

export function Shell({ admin = false, children }: { admin?: boolean; children: ReactNode }) {
  const loc = useLocation()
  const nav = useNavigate()
  const { user, logout } = useEnergiq()
  const [collapsed, setCollapsed] = useState(false)
  const [mobile, setMobile] = useState(false)
  const [notifs, setNotifs] = useState(false)
  const [profileMenu, setProfileMenu] = useState(false)
  const [confirmLogout, setConfirmLogout] = useState(false)

  useEffect(() => { setNotifs(false); setProfileMenu(false) }, [loc.pathname])

  // Route protection. The backend enforces authorisation independently; this only decides
  // which interface to render and never shows protected content before the session is known.
  if (!user) return <Navigate to="/login" replace />
  const isAdmin = user.role === "admin"
  if (admin !== isAdmin) return <Navigate to={isAdmin ? "/admin/dashboard" : "/dashboard"} replace />

  const navigation = admin ? adminNav : userNav
  const displayName = user.full_name
  const avatar = initials(displayName)
  return (
    <div className={`app ${collapsed ? "collapsed" : ""}`}>
      {mobile && <button className="scrim" aria-label="Close navigation" onClick={() => setMobile(false)} />}
      <aside className={`sidebar ${mobile ? "open" : ""}`}>
        <div className="side-head">
          <Logo compact />
          <button className="icon-btn collapse" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </button>
          <button className="icon-btn mobile-close" onClick={() => setMobile(false)} aria-label="Close navigation"><X /></button>
        </div>
        {admin && <div className="admin-label"><ShieldCheck /> <span>System Admin</span></div>}
        <nav aria-label="Main navigation">
          {navigation.map(([name, path, Icon, badge]) => (
            <Link key={path} to={path} onClick={() => setMobile(false)}
              className={loc.pathname === path || loc.pathname.startsWith(path + "/") ? "active" : ""}
              aria-current={loc.pathname === path ? "page" : undefined} title={collapsed ? name : undefined}>
              <Icon />
              <span>{name}</span>
              {badge && <em>{badge}</em>}
            </Link>
          ))}
        </nav>
        <div className="side-bottom">
          {admin ? (
            <>
              <Link className="side-action" to="/admin/profile"><User /><span>Administrator Profile</span></Link>
              <button className="side-action" onClick={() => setConfirmLogout(true)}><LogOut /><span>Logout</span></button>
            </>
          ) : (
            <>
              <Link to="/settings"><Settings /><span>Settings</span></Link>
              <Link to="/help"><CircleHelp /><span>Help & Support</span></Link>
              <div className="sidebar-profile">
                {profileMenu && (
                  <div className="profile-menu">
                    <Link to="/profile"><User /> View profile</Link>
                    <button onClick={() => setConfirmLogout(true)}><LogOut /> Log out</button>
                  </div>
                )}
                <button className="profile-mini" onClick={() => setProfileMenu(!profileMenu)} aria-expanded={profileMenu}>
                  <Avatar name={avatar} />
                  <span><b>{displayName}</b><small>{user.email}</small></span>
                  <ChevronRight />
                </button>
              </div>
            </>
          )}
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <button className="icon-btn menu-btn" onClick={() => setMobile(true)} aria-label="Open navigation"><Menu /></button>
          <div>
            <small>{admin ? "Administration" : "Workspace"}</small>
            <b>{pageTitle(loc.pathname)}</b>
          </div>
          <div className="header-actions">
            {!admin && <BuildingSelect compact />}
            {!admin && (
              <div className="popover-wrap">
                <button className="icon-btn notif" onClick={() => setNotifs(!notifs)} aria-label="Recent bill activity" aria-expanded={notifs}>
                  <Bell />
                </button>
                {notifs && <Notifications close={() => setNotifs(false)} />}
              </div>
            )}
            <button className="avatar-btn" onClick={() => nav(admin ? "/admin/profile" : "/profile")} aria-label="Open profile">
              <Avatar name={avatar} />
              <ChevronDown />
            </button>
          </div>
        </header>
        <main className="content">{children}</main>
      </div>
      {confirmLogout && (
        <LogoutDialog close={() => setConfirmLogout(false)} confirm={() => { setConfirmLogout(false); logout().finally(() => nav("/login")) }} />
      )}
    </div>
  )
}

export function pageTitle(path: string) {
  const parts = path.split("/").filter(Boolean)
  const map: Record<string, string> = {
    dashboard: "Dashboard", buildings: "Buildings", bills: "Bill History", analytics: "Energy Analytics",
    recommendations: "Recommendations", simulator: "What-If Simulator", copilot: "AI Energy Copilot",
    anomalies: "Anomaly Detection", reports: "Reports", profile: "My Profile", settings: "Settings",
    help: "Help & Support", users: "User Management", monitoring: "System Status", activity: "Activity Logs",
  }
  for (let i = parts.length - 1; i >= 0; i--) if (map[parts[i]]) return parts[0] !== "admin" && parts[i] === "buildings" ? "My Buildings" : map[parts[i]]
  return "EnergiQ"
}
