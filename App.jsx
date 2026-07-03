import React, { useState, useEffect, useRef } from 'react'
import Sidebar from './components/Sidebar'
import AuthView from './components/AuthView'
import DashboardView from './components/DashboardView'
import QueuesList from './components/QueuesList'
import JobsTable from './components/JobsTable'
import WorkersGrid from './components/WorkersGrid'
import OrgsProjectsView from './components/OrgsProjectsView'

function App() {
  const [token, setToken] = useState(localStorage.getItem('token') || '')
  const [user, setUser] = useState(null)
  const [orgs, setOrgs] = useState([])
  const [projects, setProjects] = useState([])
  const [selectedOrgId, setSelectedOrgId] = useState(null)
  const [selectedProjectId, setSelectedProjectId] = useState(null)
  const [activeTab, setActiveTab] = useState('dashboard')
  const [dashboardStats, setDashboardStats] = useState(null)
  const [queues, setQueues] = useState([])
  const [sidebarOpen, setSidebarOpen] = useState(true)
  
  const statsInterval = useRef(null)

  // Configure global API fetch helper with auth header
  const apiFetch = async (endpoint, options = {}) => {
    const headers = {
      'Content-Type': 'application/json',
      ...options.headers,
    }
    
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }

    const res = await fetch(endpoint, {
      ...options,
      headers
    })

    if (res.status === 401) {
      // Auth expired
      handleLogout()
      throw new Error("Session expired. Please log in again.")
    }

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}))
      throw new Error(errorData.detail || `API request failed with status ${res.status}`)
    }

    if (res.status === 204) return null
    return await res.json()
  }

  const handleLogin = (newToken) => {
    localStorage.setItem('token', newToken)
    setToken(newToken)
  }

  const handleLogout = () => {
    localStorage.removeItem('token')
    setToken('')
    setUser(null)
    setOrgs([])
    setProjects([])
    setSelectedOrgId(null)
    setSelectedProjectId(null)
    setDashboardStats(null)
    setQueues([])
    setActiveTab('dashboard')
  }

  // Fetch current user details
  useEffect(() => {
    if (!token) return
    
    apiFetch('/api/v1/auth/me')
      .then(userData => {
        setUser(userData)
        return apiFetch('/api/v1/organizations')
      })
      .then(orgData => {
        setOrgs(orgData)
        if (orgData.length > 0) {
          setSelectedOrgId(orgData[0].id)
        }
      })
      .catch(err => {
        console.error("Initial load error: ", err)
        handleLogout()
      })
  }, [token])

  // Fetch projects when selected organization changes
  useEffect(() => {
    if (!token || !selectedOrgId) return

    apiFetch(`/api/v1/projects?organization_id=${selectedOrgId}`)
      .then(projData => {
        setProjects(projData)
        if (projData.length > 0) {
          setSelectedProjectId(projData[0].id)
        } else {
          setSelectedProjectId(null)
          setQueues([])
          setDashboardStats(null)
        }
      })
      .catch(err => {
        console.error("Fetch projects error: ", err)
      })
  }, [selectedOrgId, token])

  // Fetch queues and stats when selected project changes
  const fetchProjectData = () => {
    if (!token || !selectedProjectId) return

    // Fetch queues
    apiFetch(`/api/v1/queues?project_id=${selectedProjectId}`)
      .then(queueData => setQueues(queueData))
      .catch(err => console.error("Fetch queues error: ", err))

    // Fetch dashboard stats
    apiFetch(`/api/v1/dashboard/stats?project_id=${selectedProjectId}`)
      .then(stats => setDashboardStats(stats))
      .catch(err => console.error("Fetch dashboard stats error: ", err))
  }

  useEffect(() => {
    fetchProjectData()

    // Poll stats every 3 seconds for near real-time updates
    if (statsInterval.current) clearInterval(statsInterval.current)
    
    if (token && selectedProjectId) {
      statsInterval.current = setInterval(() => {
        apiFetch(`/api/v1/dashboard/stats?project_id=${selectedProjectId}`)
          .then(stats => setDashboardStats(stats))
          .catch(err => console.error("Polled stats error: ", err))
      }, 3000)
    }

    return () => {
      if (statsInterval.current) clearInterval(statsInterval.current)
    }
  }, [selectedProjectId, token])

  const refreshOrgs = async () => {
    try {
      const orgData = await apiFetch('/api/v1/organizations')
      setOrgs(orgData)
      return orgData
    } catch (e) {
      console.error(e)
    }
  }

  const refreshProjects = async (orgId) => {
    try {
      const projData = await apiFetch(`/api/v1/projects?organization_id=${orgId}`)
      setProjects(projData)
      return projData
    } catch (e) {
      console.error(e)
    }
  }

  if (!token) {
    return <AuthView onLogin={handleLogin} apiFetch={apiFetch} />
  }

  return (
    <div className="app-container">
      {/* Mobile Hamburger toggle */}
      <button className="hamburger" onClick={() => setSidebarOpen(!sidebarOpen)}>
        ☰
      </button>

      <Sidebar 
        user={user}
        orgs={orgs}
        projects={projects}
        selectedOrgId={selectedOrgId}
        selectedProjectId={selectedProjectId}
        setSelectedOrgId={setSelectedOrgId}
        setSelectedProjectId={setSelectedProjectId}
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        onLogout={handleLogout}
        isOpen={sidebarOpen}
        setIsOpen={setSidebarOpen}
      />

      <main className="main-content">
        {selectedProjectId || activeTab === 'config' ? (
          <>
            {activeTab === 'dashboard' && selectedProjectId && (
              <DashboardView 
                stats={dashboardStats} 
                apiFetch={apiFetch}
                selectedProjectId={selectedProjectId}
                setActiveTab={setActiveTab}
              />
            )}
            
            {activeTab === 'queues' && selectedProjectId && (
              <QueuesList 
                queues={queues} 
                selectedProjectId={selectedProjectId}
                apiFetch={apiFetch}
                onRefresh={fetchProjectData}
              />
            )}
            
            {activeTab === 'jobs' && selectedProjectId && (
              <JobsTable 
                queues={queues}
                selectedProjectId={selectedProjectId}
                apiFetch={apiFetch}
                onRefresh={fetchProjectData}
              />
            )}
            
            {activeTab === 'workers' && selectedProjectId && (
              <WorkersGrid 
                apiFetch={apiFetch}
              />
            )}

            {activeTab === 'config' && (
              <OrgsProjectsView 
                orgs={orgs}
                projects={projects}
                selectedOrgId={selectedOrgId}
                apiFetch={apiFetch}
                onOrgCreated={async (newOrg) => {
                  const updatedOrgs = await refreshOrgs()
                  if (updatedOrgs) setSelectedOrgId(newOrg.id)
                }}
                onProjectCreated={async (newProj) => {
                  const updatedProjects = await refreshProjects(selectedOrgId)
                  if (updatedProjects) setSelectedProjectId(newProj.id)
                  setActiveTab('dashboard')
                }}
              />
            )}
          </>
        ) : (
          <div className="glass-panel" style={{ textAlign: 'center', marginTop: '60px' }}>
            <h2 style={{ fontSize: '1.8rem', marginBottom: '16px', fontFamily: 'var(--font-display)' }}>
              Welcome to QueuePilot AI ✈️
            </h2>
            <p style={{ color: 'var(--text-secondary)', marginBottom: '24px', maxWidth: '500px', margin: '0 auto 24px auto' }}>
              To get started, you need to configure an Organization and a Project. Let's create your workspace now.
            </p>
            <button className="btn btn-primary" onClick={() => setActiveTab('config')}>
              Create Organization & Project
            </button>
          </div>
        )}
      </main>
    </div>
  )
}

export default App
