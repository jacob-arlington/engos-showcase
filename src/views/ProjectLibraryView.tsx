import React from 'react';
import { useAppStore } from '../store';
import { BookOpen, Plus, Search, Tag, Film, Link2, X, Trash2, Edit3, Bot, Filter, Home } from 'lucide-react';
import type { ViewId } from '../types';
import CustomSelect from '../components/ui/CustomSelect';
import './ProjectLibraryView.css';

interface Resource {
  id: string;
  title: string;
  category: string;
  url?: string;
  author?: string;
  accessInfo?: string;
  duration?: string;
  description?: string;
}

const DEFAULT_DOCS = [{ id: 'doc-1', title: 'Architecture Guide', category: 'Architecture', author: 'Engineering' }];
const DEFAULT_MEDIA = [
  { id: 'media-1', title: 'Product Demo Video', category: 'Demo', duration: '12 min', url: '' },
  { id: 'media-2', title: 'Architecture Walkthrough', category: 'Tutorial', duration: '25 min', url: '' },
];
const DEFAULT_LINKS = [
  { id: 'link-1', title: 'Design System', category: 'Figma', url: 'https://figma.com' },
  { id: 'link-2', title: 'API Documentation', category: 'External', url: '' },
];

export const ProjectLibraryView: React.FC = () => {
  const { setChatOverride, setChatHidden, baseView, setView } = useAppStore();
  const [searchTerm, setSearchTerm] = React.useState('');
  const [showModal, setShowModal] = React.useState(false);
  const [resourceType, setResourceType] = React.useState<'documentation' | 'media' | 'links'>('documentation');
  const [editingId, setEditingId] = React.useState<string | null>(null);
  const [selectedIds, setSelectedIds] = React.useState<string[]>([]);
  const [resourceTitle, setResourceTitle] = React.useState('');
  const [resourceCategory, setResourceCategory] = React.useState('');
  const [resourceUrl, setResourceUrl] = React.useState('');
  const [resourceAuthor, setResourceAuthor] = React.useState('');
  const [resourceAccessInfo, setResourceAccessInfo] = React.useState('');
  const [resourceDuration, setResourceDuration] = React.useState('');
  const [resourceDescription, setResourceDescription] = React.useState('');
  
  const [docs, setDocs] = React.useState<Resource[]>(DEFAULT_DOCS);
  const [media, setMedia] = React.useState<Resource[]>(DEFAULT_MEDIA);
  const [links, setLinks] = React.useState<Resource[]>(DEFAULT_LINKS);

  const categoryOptions = {
    documentation: ['Architecture', 'API', 'Design', 'Process', 'Other'],
    media: ['Demo', 'Tutorial', 'Webinar', 'Recording', 'Presentation'],
    links: ['Figma', 'GitHub', 'Jira', 'External', 'Reference'],
  };

  const handleOpenModal = (type: 'documentation' | 'media' | 'links') => {
    setResourceType(type);
    setEditingId(null);
    setResourceCategory('');
    setResourceTitle('');
    setResourceUrl('');
    setResourceAuthor('');
    setResourceAccessInfo('');
    setResourceDuration('');
    setResourceDescription('');
    setShowModal(true);
  };

  const handleEditResource = (type: 'documentation' | 'media' | 'links', resource: Resource) => {
    setResourceType(type);
    setEditingId(resource.id);
    setResourceCategory(resource.category || '');
    setResourceTitle(resource.title || '');
    setResourceUrl(resource.url || '');
    setResourceAuthor(resource.author || '');
    setResourceAccessInfo(resource.accessInfo || '');
    setResourceDuration(resource.duration || '');
    setResourceDescription(resource.description || '');
    setShowModal(true);
  };

  const handleToggleSelection = (id: string) => {
    setSelectedIds((current) =>
      current.includes(id) ? current.filter((value) => value !== id) : [...current, id]
    );
  };

  const handleDeleteSelected = () => {
    if (!selectedIds.length) return;
    setDocs((current) => current.filter((item) => !selectedIds.includes(item.id)));
    setMedia((current) => current.filter((item) => !selectedIds.includes(item.id)));
    setLinks((current) => current.filter((item) => !selectedIds.includes(item.id)));
    setSelectedIds([]);
  };

  const handleDeleteResource = (type: 'documentation' | 'media' | 'links', id: string) => {
    if (type === 'documentation') setDocs((current) => current.filter((item) => item.id !== id));
    if (type === 'media') setMedia((current) => current.filter((item) => item.id !== id));
    if (type === 'links') setLinks((current) => current.filter((item) => item.id !== id));
    setSelectedIds((current) => current.filter((value) => value !== id));
  };

  const handleSendToRI = (item: Resource) => {
    const details = [
      item.category ? `Category: ${item.category}` : '',
      item.author ? `Author: ${item.author}` : '',
      item.duration ? `Duration: ${item.duration}` : '',
      item.description ? `Description: ${item.description}` : '',
      item.url ? `URL: ${item.url}` : '',
      item.accessInfo ? `Access: ${item.accessInfo}` : '',
    ].filter(Boolean).join('. ');

    setChatOverride({
      pills: [item.title, 'Library'],
      messages: [{
        role: 'bot',
        text: `I can see the **${item.title}** library item${details ? ` — ${details}` : ''}. What would you like to know?`
      }],
      placeholder: `Ask about ${item.title}...`,
      quickPrompts: [
        `Analyse ${item.title} and suggest insights`,
        `What's relevant about ${item.title} for my current project?`
      ]
    });
    setChatHidden(false);
  };

  const handleSendToRIBulk = () => {
    if (!selectedIds.length) return;
    const all = [...docs, ...media, ...links].filter(item => selectedIds.includes(item.id));
    const names = all.map(item => item.title).join(', ');
    const details = all.map(item => [
      item.category ? `Category: ${item.category}` : '',
      item.author ? `Author: ${item.author}` : '',
      item.description ? `Description: ${item.description}` : '',
    ].filter(Boolean).join('; ')).join(' | ');

    setChatOverride({
      pills: [names, 'Library'],
      messages: [{
        role: 'bot',
        text: `I can see **${all.length} selected items** — ${names}. ${details ? `Details: ${details}` : ''} What would you like to know?`
      }],
      placeholder: `Ask about these items...`,
      quickPrompts: [
        `Analyse these items and suggest patterns`,
        `What's most relevant for my current project?`
      ]
    });
    setChatHidden(false);
  };

  const goBackToProject = () => {
    const previousView = (baseView === 'projectsettings' || baseView === 'projectlibrary') ? 'dashboard' : baseView;
    setView(previousView as ViewId);
  };

  const handleSaveResource = () => {
    if (!resourceTitle.trim() || !resourceCategory.trim()) return;

    const prefix = resourceType === 'documentation' ? 'doc-' : resourceType === 'media' ? 'media-' : 'link-';
    const newResource: Resource = {
      id: editingId || prefix + Date.now().toString(),
      title: resourceTitle,
      category: resourceCategory,
      ...(resourceUrl && { url: resourceUrl }),
      ...(resourceAuthor && { author: resourceAuthor }),
      ...(resourceAccessInfo && { accessInfo: resourceAccessInfo }),
      ...(resourceDuration && { duration: resourceDuration }),
      ...(resourceDescription && { description: resourceDescription }),
    };

    const updateList = (list: Resource[], setter: React.Dispatch<React.SetStateAction<Resource[]>>) => {
      if (editingId) {
        setter(list.map((item) => (item.id === editingId ? newResource : item)));
      } else {
        setter([...list, newResource]);
      }
    };

    if (resourceType === 'documentation') updateList(docs, setDocs);
    if (resourceType === 'media') updateList(media, setMedia);
    if (resourceType === 'links') updateList(links, setLinks);

    setEditingId(null);
    setResourceTitle('');
    setResourceCategory('');
    setResourceUrl('');
    setResourceAuthor('');
    setResourceAccessInfo('');
    setResourceDuration('');
    setResourceDescription('');
    setShowModal(false);
  };

  return (
    <div className="view pl-view">
      <div className="pl-topbar">
        <div className="pl-topbar-left">
          <button
            type="button"
            className="pl-home-btn"
            onClick={goBackToProject}
            title="Back to project"
          >
            <Home size={16} />
          </button>
          <div>
            <div className="pl-page-lbl">Project Library</div>
          </div>
        </div>
        <button className="pl-add-btn" onClick={() => handleOpenModal('documentation')}>
          <Plus size={14} />
          <span>Add Resource</span>
        </button>
      </div>

      <div className="pl-container">
        <div className="pl-search-wrap">
          <Search size={14} />
          <input
            type="text"
            placeholder="Search library items..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
          <button className="pl-search-filter" title="Filter">
            <Filter size={14} />
          </button>
        </div>

        <div className="pl-categories">
          {selectedIds.length > 0 && (
            <div className="pl-bulk-bar">
              <span>{selectedIds.length} item{selectedIds.length > 1 ? 's' : ''} selected</span>
              <div className="pl-bulk-actions">
                <button className="pl-bulk-ri" onClick={handleSendToRIBulk}>
                  <Bot size={13} />
                  <span>Send to RI</span>
                </button>
                <button className="pl-bulk-delete" onClick={handleDeleteSelected}>
                  <Trash2 size={13} />
                  <span>Delete Selected</span>
                </button>
              </div>
            </div>
          )}

          <div className="pl-category">
            <div className="pl-category-head">
              <div className="pl-category-head-title">
                <BookOpen size={14} />
                <span>Documentation</span>
              </div>
              <button className="pl-category-add-btn" onClick={() => handleOpenModal('documentation')}>
                <Plus size={12} />
                <span>Add Documentation</span>
              </button>
            </div>
            <div className="pl-items">
              {docs.map((item) => (
                <div key={item.id} className={`pl-item${selectedIds.includes(item.id) ? ' pl-item-selected' : ''}`}>
                  <label className="pl-item-check">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(item.id)}
                      onChange={() => handleToggleSelection(item.id)}
                    />
                    <span className="pl-item-check-mark" />
                  </label>
                  <div className="pl-item-content" onClick={() => handleEditResource('documentation', item)}>
                    <div className="pl-item-title">{item.title}</div>
                    <div className="pl-item-meta">
                      <Tag size={11} />
                      <span>{item.category}</span>
                    </div>
                  </div>
                  <div className="pl-item-actions">
                    <button className="pl-item-action-btn pl-item-ri" title="Send to RI" onClick={() => handleSendToRI(item)}>
                      <Bot size={13} />
                    </button>
                    <button className="pl-item-action-btn pl-item-edit" title="Edit" onClick={() => handleEditResource('documentation', item)}>
                      <Edit3 size={13} />
                    </button>
                    <button className="pl-item-action-btn pl-item-delete" title="Delete" onClick={() => handleDeleteResource('documentation', item.id)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="pl-category">
            <div className="pl-category-head">
              <div className="pl-category-head-title">
                <Film size={14} />
                <span>Media</span>
              </div>
              <button className="pl-category-add-btn" onClick={() => handleOpenModal('media')}>
                <Plus size={12} />
                <span>Add Media</span>
              </button>
            </div>
            <div className="pl-items">
              {media.map((item) => (
                <div key={item.id} className={`pl-item${selectedIds.includes(item.id) ? ' pl-item-selected' : ''}`}>
                  <label className="pl-item-check">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(item.id)}
                      onChange={() => handleToggleSelection(item.id)}
                    />
                    <span className="pl-item-check-mark" />
                  </label>
                  <div className="pl-item-content" onClick={() => handleEditResource('media', item)}>
                    <div className="pl-item-title">{item.title}</div>
                    <div className="pl-item-meta">
                      <Tag size={11} />
                      <span>{item.category}</span>
                      {item.duration &&<span className="pl-item-duration">{item.duration}</span>}
                    </div>
                  </div>
                  <div className="pl-item-actions">
                    <button className="pl-item-action-btn pl-item-ri" title="Send to RI" onClick={() => handleSendToRI(item)}>
                      <Bot size={13} />
                    </button>
                    <button className="pl-item-action-btn pl-item-edit" title="Edit" onClick={() => handleEditResource('media', item)}>
                      <Edit3 size={13} />
                    </button>
                    <button className="pl-item-action-btn pl-item-delete" title="Delete" onClick={() => handleDeleteResource('media', item.id)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="pl-category">
            <div className="pl-category-head">
              <div className="pl-category-head-title">
                <Link2 size={14} />
                <span>Links</span>
              </div>
              <button className="pl-category-add-btn" onClick={() => handleOpenModal('links')}>
                <Plus size={12} />
                <span>Add Link</span>
              </button>
            </div>
            <div className="pl-items">
              {links.map((item) => (
                <div key={item.id} className={`pl-item${selectedIds.includes(item.id) ? ' pl-item-selected' : ''}`}>
                  <label className="pl-item-check">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(item.id)}
                      onChange={() => handleToggleSelection(item.id)}
                    />
                    <span className="pl-item-check-mark" />
                  </label>
                  <div className="pl-item-content" onClick={() => handleEditResource('links', item)}>
                    <div className="pl-item-title">{item.title}</div>
                    <div className="pl-item-meta">
                      <Tag size={11} />
                      <span>{item.category}</span>
                    </div>
                  </div>
                  <div className="pl-item-actions">
                    <button className="pl-item-action-btn pl-item-ri" title="Send to RI" onClick={() => handleSendToRI(item)}>
                      <Bot size={13} />
                    </button>
                    <button className="pl-item-action-btn pl-item-edit" title="Edit" onClick={() => handleEditResource('links', item)}>
                      <Edit3 size={13} />
                    </button>
                    <button className="pl-item-action-btn pl-item-delete" title="Delete" onClick={() => handleDeleteResource('links', item.id)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {showModal && (
        <div className="pl-modal-overlay" onClick={() => setShowModal(false)}>
          <div className="pl-modal" onClick={(e) => e.stopPropagation()}>
            <div className="pl-modal-head">
                            <span>{editingId ? 'Edit' : 'Add'} {resourceType.charAt(0).toUpperCase() + resourceType.slice(1)}</span>
              <button onClick={() => setShowModal(false)}>
                <X size={16} />
              </button>
            </div>

            <div className="pl-modal-body">
              <div className="pl-form-field">
                <label className="pl-form-label">Title</label>
                <input
                  type="text"
                  className="pl-form-input"
                  placeholder="Enter resource title..."
                  value={resourceTitle}
                  onChange={(e) => setResourceTitle(e.target.value)}
                />
              </div>

              <div className="pl-form-field">
                <label className="pl-form-label">Category</label>
                <CustomSelect
                  value={resourceCategory}
                  onChange={(e) => setResourceCategory(e.target.value)}
                >
                  <option value="">Select a category...</option>
                  {categoryOptions[resourceType].map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </CustomSelect>
              </div>

              {resourceType === 'documentation' && resourceCategory === 'API' && (
                <>
                  <div className="pl-form-field">
                    <label className="pl-form-label">API URL</label>
                    <input
                      type="url"
                      className="pl-form-input"
                      placeholder="https://api.example.com/v1/docs"
                      value={resourceUrl}
                      onChange={(e) => setResourceUrl(e.target.value)}
                    />
                  </div>
                  <div className="pl-form-field">
                    <label className="pl-form-label">Access information</label>
                    <input
                      type="text"
                      className="pl-form-input"
                      placeholder="API key, token, or access notes"
                      value={resourceAccessInfo}
                      onChange={(e) => setResourceAccessInfo(e.target.value)}
                    />
                  </div>
                </>
              )}

              {resourceType === 'documentation' && resourceCategory !== 'API' && (
                <div className="pl-form-field">
                  <label className="pl-form-label">Author / Owner</label>
                  <input
                    type="text"
                    className="pl-form-input"
                    placeholder="Enter author or owner"
                    value={resourceAuthor}
                    onChange={(e) => setResourceAuthor(e.target.value)}
                  />
                </div>
              )}

              {resourceType === 'media' && (
                <>
                  <div className="pl-form-field">
                    <label className="pl-form-label">Media URL</label>
                    <input
                      type="url"
                      className="pl-form-input"
                      placeholder="https://youtu.be/..."
                      value={resourceUrl}
                      onChange={(e) => setResourceUrl(e.target.value)}
                    />
                  </div>
                  <div className="pl-form-field">
                    <label className="pl-form-label">Duration</label>
                    <input
                      type="text"
                      className="pl-form-input"
                      placeholder="e.g. 12 min"
                      value={resourceDuration}
                      onChange={(e) => setResourceDuration(e.target.value)}
                    />
                  </div>
                </>
              )}

              {resourceType === 'links' && (
                <div className="pl-form-field">
                  <label className="pl-form-label">Link URL</label>
                  <input
                    type="url"
                    className="pl-form-input"
                    placeholder="https://..."
                    value={resourceUrl}
                    onChange={(e) => setResourceUrl(e.target.value)}
                  />
                </div>
              )}

              {(resourceType === 'documentation' || resourceType === 'media' || resourceType === 'links') && (
                <div className="pl-form-field">
                  <label className="pl-form-label">Description</label>
                  <textarea
                    className="pl-textarea"
                    placeholder="Optional notes, summary, or instructions"
                    value={resourceDescription}
                    onChange={(e) => setResourceDescription(e.target.value)}
                  />
                </div>
              )}
            </div>

            <div className="pl-modal-footer">
              <button
                className="pl-modal-cancel"
                onClick={() => setShowModal(false)}
              >
                Cancel
              </button>
              <button
                className="pl-modal-submit"
                onClick={handleSaveResource}
                disabled={!resourceTitle.trim() || !resourceCategory.trim()}
              >
                {editingId ? 'Update' : 'Add'} Resource
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
