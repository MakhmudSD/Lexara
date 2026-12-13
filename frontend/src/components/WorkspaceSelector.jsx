import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { createWorkspaceInvite, deleteWorkspace, listWorkspaces, quickCreateWorkspace } from '../api/workspace';
import { useTranslation } from '../i18n/useTranslation';
import '../styles/WorkspaceSelector.css';

// Workspace names cannot contain control characters.
// eslint-disable-next-line no-control-regex
const NAME_RE = /^[^\x00-\x1F\x7F<>:"/\\|?*]{1,40}$/;

function WorkspaceSelector({
  workspaceId,
  workspaceName,
  onWorkspaceChange,
  onWorkspaceNameChange,
  onConnectionError,
  onCreatingChange,
}, ref) {
  const { t } = useTranslation();
  const [workspaces, setWorkspaces] = useState([]);
  const [loadingWorkspaces, setLoadingWorkspaces] = useState(true);
  const [nameInput, setNameInput] = useState(workspaceName || '');
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [workspaceError, setWorkspaceError] = useState('');
  const [menuOpenId, setMenuOpenId] = useState(null);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const createInputRef = useRef(null);

  // Close three-dot menu when clicking outside any .ws-menu-wrap element
  useEffect(() => {
    if (!menuOpenId) return;
    const handle = (e) => {
      if (!e.target.closest('.ws-menu-wrap')) {
        setMenuOpenId(null);
      }
    };
    document.addEventListener('mousedown', handle);
    return () => document.removeEventListener('mousedown', handle);
  }, [menuOpenId]);

  const loadWorkspaces = useCallback(async () => {
    try {
      const response = await listWorkspaces();
      const items = Array.isArray(response)
        ? response
        : Array.isArray(response?.workspaces)
          ? response.workspaces
          : Array.isArray(response?.data)
            ? response.data
            : [];
      setWorkspaces(items);
      setWorkspaceError('');
    } catch (err) {
      setWorkspaces([]);
      setWorkspaceError(err.message || t('connection_error'));
    } finally {
      setLoadingWorkspaces(false);
    }
  }, [t]);

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) loadWorkspaces();
    });
    return () => { cancelled = true; };
  }, [loadWorkspaces]);

  const normalizedName = nameInput.trim();

  const handleSelectWorkspace = (workspace) => {
    if (!workspace?.id) return;
    setCreateError('');
    setWorkspaceError('');
    setMenuOpenId(null);
    onWorkspaceChange(workspace.id);
    onWorkspaceNameChange(workspace.name || '');
    localStorage.setItem('workspaceId', workspace.id);
    localStorage.setItem('workspaceName', workspace.name || '');
  };

  const handleDeleteWorkspace = async (id) => {
    setMenuOpenId(null);
    try {
      await deleteWorkspace(id);
      if (workspaceId === id) {
        onWorkspaceChange('');
        onWorkspaceNameChange('');
        localStorage.removeItem('workspaceId');
        localStorage.removeItem('workspaceName');
        setNameInput('');
      }
      setLoadingWorkspaces(true);
      await loadWorkspaces();
    } catch (err) {
      setWorkspaceError(err.response?.data?.error?.message || t('workspace_delete_failed'));
    }
  };

  const handleGenerate = async () => {
    if (!normalizedName) {
      setCreateError(t('enter_project_name_first'));
      return;
    }
    if (normalizedName.length < 2) {
      setCreateError(t('project_name_min_length'));
      return;
    }
    if (!NAME_RE.test(normalizedName)) {
      setCreateError(t('name_invalid_chars'));
      return;
    }
    setCreating(true);
    setCreateError('');
    setWorkspaceError('');
    try {
      const workspace = await quickCreateWorkspace(normalizedName);
      setCreateError('');
      setNameInput('');
      setShowCreateForm(false);
      onCreatingChange?.(false);
      onWorkspaceChange(workspace.id);
      onWorkspaceNameChange(workspace.name);
      localStorage.setItem('workspaceId', workspace.id);
      localStorage.setItem('workspaceName', workspace.name);
      setLoadingWorkspaces(true);
      await loadWorkspaces();
    } catch (err) {
      setCreateError(err.response?.data?.error?.message || t('project_create_failed'));
      onConnectionError?.();
    } finally {
      setCreating(false);
    }
  };

  useImperativeHandle(ref, () => ({
    retryWorkspaceCreation: handleGenerate,
  }));

  return (
    <div className="workspace-selector">
      <div className="sidebar-section-label">{t('workspace') || 'Loyiha'}</div>
      {workspaceError && <div className="ws-create-error" role="alert">{workspaceError}</div>}
      <div className="workspace-list">
        {loadingWorkspaces && <div className="ws-loading">{t('loading') || '…'}</div>}
        {!loadingWorkspaces && workspaces.length === 0 && (
          <div className="ws-empty">{t('no_workspace') || 'No projects yet'}</div>
        )}
        {workspaces.map((ws) => (
          <div
            key={ws.id}
            className={`workspace-item-row ${ws.id === workspaceId ? 'active' : ''}`}
          >
            <button
              className="workspace-item"
              onClick={() => handleSelectWorkspace(ws)}
              title={ws.name}
            >
              {ws.name}
            </button>
            <div className="ws-menu-wrap">
              <button
                className="ws-menu-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setMenuOpenId(menuOpenId === ws.id ? null : ws.id);
                }}
                aria-label="Loyiha sozlamalari"
              >
                ···
              </button>
              {menuOpenId === ws.id && (
                <div className="ws-dropdown">
                  <button
                    className="ws-dropdown-item"
                    onClick={async (e) => {
                      e.stopPropagation();
                      try {
                        const res = await createWorkspaceInvite(ws.id);
                        await navigator.clipboard.writeText(res.invite_url);
                        setMenuOpenId(null);
                        alert('Invite link copied to clipboard!');
                      } catch {
                        alert('Failed to generate invite link.');
                      }
                    }}
                  >
                    🔗 Invite teammates
                  </button>
                  <button
                    className="ws-dropdown-item ws-dropdown-item--danger"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeleteWorkspace(ws.id, ws.name);
                    }}
                  >
                    {t('delete') || "O'chirish"}
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {!showCreateForm ? (
        <button
          className="ws-create-btn"
          onClick={() => { setShowCreateForm(true); onCreatingChange?.(true); }}
        >
          + {t('new_workspace') || 'Yangi loyiha'}
        </button>
      ) : (
        <div className="ws-create-form">
          <input
            ref={createInputRef}
            type="text"
            className="ws-create-input"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            placeholder={t('workspace_name_placeholder') || 'Loyiha nomi…'}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleGenerate();
              if (e.key === 'Escape') {
                setShowCreateForm(false);
                setNameInput('');
                setCreateError('');
              }
            }}
            autoFocus
          />
          {createError && <div className="ws-create-error">{createError}</div>}
          <div className="ws-create-actions">
            <button
              className="ws-create-submit"
              onClick={handleGenerate}
              disabled={creating || !nameInput.trim()}
            >
              {creating ? '…' : (t('create') || 'Yaratish')}
            </button>
            <button
              className="ws-create-cancel"
              onClick={() => {
                setShowCreateForm(false);
                setNameInput('');
                setCreateError('');
                onCreatingChange?.(false);
              }}
            >
              {t('cancel') || 'Bekor'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default forwardRef(WorkspaceSelector);
