import { showToast } from './utils.js';

class AuthorName extends HTMLElement {
    connectedCallback() {
        // Requires passing the author url and name

        const url = this.dataset.url;
        const name = this.dataset.name;

        this.innerHTML = `
            <span>By <a href=${url} class="author-name">${name}</a></span>
        `;
    }
}


class FollowButton extends HTMLElement {
    connectedCallback() {
        let status = this.dataset.status;
        // Requires passing serial, id, and relationship status of the person to interact with
        const foreign_author_id = this.dataset.foreign_author_id;
        const foreign_author_serial = this.dataset.foreign_author_serial;
        const author_serial = document.body.dataset.serial;
        const token = document.body.dataset.csrf_token;
        const author_data = JSON.parse(document.getElementById("author_data").textContent);

        // Re-renders the component with the new status after an action
        const setStatus = (newStatus) => {
            status = newStatus;
            this.dataset.status = newStatus;
            this.render();
        };

        // Handlers for all the different types of actions
        const onFollow = async () => {
            const res = await fetch(`/api/authors/${author_serial}/following/${encodeURIComponent(foreign_author_id)}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
                body: JSON.stringify({ type: "follow" })
            });
            if (res.ok) await updateStatus();
            else console.error(`Error sending follow request to ${foreign_author_id}. Status: ${res.status}`);
            window.hideSpinner?.();
        };

        const onUnfollow = async () => {
            const res = await fetch(`/api/authors/${author_serial}/following/${encodeURIComponent(foreign_author_id)}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) await updateStatus();
            else console.error(`Error unfollowing ${foreign_author_id}. Status: ${res.status}`);
            window.hideSpinner?.();
        };

        const onUnsendRequest = async () => {
            // Delete an outbound follow request
            const res = await fetch(`/api/authors/${author_serial}/follow_requests/${encodeURIComponent(foreign_author_id)}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) await updateStatus();
            else console.error(`Error unsending follow request to ${foreign_author_id}. Status: ${res.status}`);
            window.hideSpinner?.();
        };

        // Helper to check if we are currently following the profile author person
        const checkIfFollowing = async () => {
            const res = await fetch(`/api/authors/${author_serial}/following/${encodeURIComponent(foreign_author_id)}`);
            return res.ok; // 200 = following, 404 = not following
        };

        // Helper to check if  the profile author person is currently following us
        const checkIfTheyFollowUs = async () => {
            const res = await fetch(`/api/authors/${author_serial}/followers/${encodeURIComponent(foreign_author_id)}`);
            return res.ok; // 200 = they follow us, 404 = they don't
        };

        let statusRevision = 0;
        const updateStatus = async () => {
            const myRevision = ++statusRevision;

            const [theyFollowUs, weFollowThem] = await Promise.all([checkIfTheyFollowUs(), checkIfFollowing()]);
            if (myRevision !== statusRevision) return; // a newer updateStatus() started — discard stale result

            if (!theyFollowUs && !weFollowThem) { setStatus('Follow'); return; }
            if (weFollowThem && theyFollowUs) { setStatus('Friends'); return; }
            if (weFollowThem && !theyFollowUs) {
                // Could be a pending outgoing follow request or an accepted follow — check which
                const outboundRes = await fetch(`/api/authors/${author_serial}/follow_requests/${encodeURIComponent(foreign_author_id)}`);
                if (myRevision !== statusRevision) return;
                //if (outboundRes.ok) { setStatus('Unsend Request'); return; }
                setStatus('Unfollow');
                return;
            }

            // theyFollowUs && !weFollowThem could mean either they actually follow us or just have a request sent to us
            // we gotta get the list of follow requests to check if there's one that's for us
            const reqRes = await fetch(`/api/authors/${author_serial}/follow_requests/`);
            if (myRevision !== statusRevision) return;
            if (reqRes.ok) {
                const reqData = await reqRes.json();
                const hasPending = (reqData.items || []).some(r => r.actor?.id === foreign_author_id);
                if (hasPending) { setStatus('HANDLE'); return; }
            }
            setStatus('Follow Back');
        }

        const onAccept = async () => {
            const res = await fetch(`/api/authors/${author_serial}/followers/${encodeURIComponent(foreign_author_id)}`, {
                method: 'PUT',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) await updateStatus();
            else console.error(`Error accepting follow request from ${foreign_author_id}. Status: ${res.status}`);
            window.hideSpinner?.();
        };

        const onDeny = async () => {
            const res = await fetch(`/api/authors/${author_serial}/followers/${encodeURIComponent(foreign_author_id)}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) await updateStatus();
            else console.error(`Error denying follow request from ${foreign_author_id}. Status: ${res.status}`);
            window.hideSpinner?.();
        };

        this.render = async () => {
            if (status === 'HANDLE') {
                // The profile author person requested to follow us so we show the accept or deny buttons
                this.innerHTML = `
                    <div style="display: flex; gap: var(--space-2); align-items: center;">
                        <button class="btn accept-btn">Accept</button>
                        <button class="btn btn-muted deny-btn">Deny</button>
                    </div>
                `;
                this.querySelector('.accept-btn').addEventListener('click', onAccept);
                this.querySelector('.deny-btn').addEventListener('click', onDeny);
            } else {
                const label = status || 'Follow';
                this.innerHTML = `<button class="btn follow-button${status === 'Unfollow' || status === 'Unsend Request' || status === 'Friends' ? ' btn-muted' : ''}">${label}</button>`;
                const handler = {
                    'Follow': onFollow,
                    'Follow Back': onFollow,
                    'Unfollow': onUnfollow,
                    'Unsend Request': onUnsendRequest,
                    'Friends': onUnfollow
                }[status] ?? onFollow;
                this.querySelector('.follow-button').addEventListener('click', handler);
            }
        };

        updateStatus()

        this.render();
    }
}


class LikeButton extends HTMLElement {
    // Reusable like control for entries and comments.

    connectedCallback() {
        const url = this.dataset.url;
        const token = document.body.dataset.csrf_token;
        const actorSerial = document.body.dataset.serial;
        const authorSerial = this.dataset.author_serial || actorSerial;
        const objectId = this.dataset.object_id || this.dataset.entry_id;
        const likeCheckUrl = this.dataset.like_check_url || (actorSerial ? `${url}${actorSerial}` : null);
        const variant = this.dataset.variant;
        const isAuthenticated = Boolean(actorSerial);

        this.innerHTML = `
            <button id="likeBtn" class="btn like-btn${variant === 'comment' ? ' comment-like-btn' : ''}">
                <svg 
                    xmlns="http://www.w3.org/2000/svg" 
                    width="24" 
                    height="24" 
                    viewBox="0 0 24 24" 
                    fill="none" 
                    stroke="currentColor" 
                    stroke-width="2" 
                    stroke-linecap="round" 
                    stroke-linejoin="round" 
                    class="heart-icon"
                >
                    <path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>
                </svg>
                <span id="likeCount">0</span>
            </button>
        `;

        const likeCountEl = this.querySelector("#likeCount");
        const likeBtn = this.querySelector("#likeBtn");

        if (!isAuthenticated) {
            likeBtn.title = "Log in to like";
        }

        // Load Likes
        const likes = async function () {
            const likesRes = await fetch(
                `${url}?page=1&size=50`,
                {
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': token
                    }
                }
            );
            if (likesRes.ok) {
                const likesData = await likesRes.json();
                likeCountEl.textContent = `${likesData.count || 0}`;
            } else if (likesRes.status == 404) console.error("Couldn't find entry.");
        }

        // Check if we have liked
        const liked = async function () {
            if (!likeCheckUrl) return;

            const likedRes = await fetch(
                likeCheckUrl,
                {
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': token
                    }
                }
            );
            if (likedRes.status == 204 && likeBtn) likeBtn.classList.add('liked');
            else if (likedRes.status == 404) console.error("Couldn't find entry.");
        }

        try {
            likes();
            liked();
        } catch (error) {
            console.error("Like failed to send:", error);
        }

        likeBtn.addEventListener("click", async () => {
            if (!isAuthenticated) return;
        
            likeBtn.disabled = true;
            const wasLiked = likeBtn.classList.contains('liked');

            likeBtn.disabled = true;

            try {
                const payload = {
                    object: objectId
                };
                const res = await fetch(`/api/authors/${authorSerial}/liked/`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': token
                    },
                    body: JSON.stringify(payload)
                });

                if (res.status === 201) {
                    likeCountEl.textContent = `${parseInt(likeCountEl.textContent) + 1}`;
                    likeBtn.classList.add("liked");
                } else if (res.status === 204) {
                    likeCountEl.textContent = `${Math.max(0, parseInt(likeCountEl.textContent) - 1)}`;
                    likeBtn.classList.remove("liked");
                }
            } catch (e) {
                console.error("Like failed", e);
            } finally {
                likeBtn.disabled = false;
            }
        });
    }
}

class BurgerMenu extends HTMLElement {

    constructor() {
        super();

        // I didn't realize you can type hint until now and I am extatic (sadly doesn't enforce it but eh)
        /** @type {Record<string, Function>} */
        this._items = {};
    }

    // Sets the itesm to your records to call later and only renders when you give it the items
    set items(record) {
        if (typeof record !== 'object' || record === null || Array.isArray(record)) {
            console.error("BurgerMenu Error: 'items' must be a Record object.");
            return;
        }

        for (const [key, func] of Object.entries(record)) {
            if (typeof func !== 'function') {
                console.error(`ActionMenu Error: The value for '${key}' must be a function.`);
                return;
            }
        }

        this._items = record;
        this.renderMenu();
    }

    get items() {
        return this._items;
    }

    renderMenu() {
        // Just cuz we don't want anything other than what we set in here
        this.innerHTML = `
        <button class="btn burger-menu-kebab" aria-label="Open menu">
            <span>&#8942;</span> 
        </button>`;
        this.classList.add('burger-menu');

        let button = this.querySelector('.burger-menu-kebab');
        const menuArea = document.createElement('div');
        menuArea.classList.add('burger-menu-dropdown');
        this.appendChild(menuArea);

        // Capture the click on the button
        button.addEventListener('click', () => menuArea.classList.toggle('show'));

        document.addEventListener('click', (e) => {
            if (!this.contains(e.target)) menuArea.classList.remove('show');
        });

        for (const [label, func] of Object.entries(this._items)) {
            const btn = document.createElement('button');
            btn.classList.add('burger-menu-btn');
            btn.innerText = label;
            btn.addEventListener('click', func);
            menuArea.appendChild(btn);
        }
    }
}

class CommentSection extends HTMLElement {

    connectedCallback() {

        const authenticated = this.dataset.authenticated;
        const currentAuthorSerial = document.body.dataset.serial;
        const currentAuthorDataEl = document.getElementById("author_data");
        const currentAuthor = currentAuthorDataEl ? JSON.parse(currentAuthorDataEl.textContent) : null;

        this.innerHTML = `
            <div style="display: flex; justify-content: center; margin: var(--space-4) 0;">
                <button id="toggleCommentsBtn" class="btn btn-muted">Show Comments</button>
            </div>
            <div id="commentsArea" style="display: none;">
                <h3><span id="commentCount">0</span> Comments</h3>
                ${authenticated === 'True' ? `
                <form id="commentForm" class="comment-form">
                <textarea id="commentContent" class="comment-textarea" rows="3" placeholder="Write a comment..." required></textarea>
                <br>
                <button type="submit" class="btn">Post Comment</button>
                </form>
                <br>` : `<p class="comment-login-msg">You must be logged in to post a comment.</p>`}
                <div id="commentsList" class="comments-list">
                    <!-- Comments will be injected here -->
                    <p id="noCommentsMsg" class="comments-empty">No comments yet. Be the first!</p>
                </div>
            </div>
        `;

        const commentsList = this.querySelector("#commentsList");
        const commentCountEl = this.querySelector("#commentCount");
        const noCommentsMsg = this.querySelector("#noCommentsMsg");
        const commentForm = this.querySelector("#commentForm");
        const commentContent = this.querySelector("#commentContent");

        const toggleBtn = this.querySelector("#toggleCommentsBtn");
        const commentsArea = this.querySelector("#commentsArea");

        let commentsVisible = false;
        toggleBtn.addEventListener('click', () => {
            commentsVisible = !commentsVisible;
            if (commentsVisible) {
                commentsArea.style.display = 'block';
                toggleBtn.textContent = 'Hide Comments';
            } else {
                commentsArea.style.display = 'none';
                toggleBtn.textContent = 'Show Comments';
            }
        });

        const token = document.body.dataset.csrf_token;
        const authorSerial = this.dataset.author_serial;
        const entry_id = this.dataset.entry_id;
        const entrySerial = this.dataset.entry_serial;

        async function deleteComment(commentSerial) {
            if (authenticated !== 'True') return false;

            const res = await fetch(`/api/comments/${commentSerial}/`, {
                method: 'DELETE',
                headers: {
                    'X-CSRFToken': token
                }
            });

            return res.ok;
        }

        function buildCommentActions(comment) {
            const canDelete = authenticated === 'True' && currentAuthor && currentAuthor.id === comment.author.id;

            return `
                <div class="comment-actions">
                    <like-button
                        data-variant="comment"
                        data-url="/api/authors/${authorSerial}/entries/${entrySerial}/comments/${encodeURIComponent(comment.id)}/likes/"
                        data-like_check_url="${currentAuthorSerial ? `/api/authors/${authorSerial}/entries/${entrySerial}/comments/${encodeURIComponent(comment.id)}/likes/${currentAuthorSerial}` : ''}"
                        data-author_serial="${currentAuthorSerial || ''}"
                        data-object_id="${comment.id}"
                    ></like-button>
                    ${canDelete ? `<button class="btn btn-muted comment-delete-btn">Delete</button>` : ''}
                </div>
            `;
        }

        // Fetch likes and comments for initial laod and reloads
        async function loadInteractions() {
            try {
                // Load Comments
                const commentsRes = await fetch(`/api/authors/${authorSerial}/entries/${entrySerial}/comments/?page=1&size=50`);
                if (commentsRes.ok) {
                    const commentsData = await commentsRes.json();
                    commentCountEl.textContent = commentsData.count || 0;

                    if (commentsData.count > 0 && commentsData.src && commentsData.src.length > 0) {
                        noCommentsMsg.style.display = "none";
                        commentsList.innerHTML = "";
                        for (const c of commentsData.src) {
                            const commentDiv = document.createElement("div");
                            commentDiv.className = "notification";
                            const pDate = new Intl.DateTimeFormat('en-US', {
                                month: 'short', day: 'numeric', hour: 'numeric', minute: 'numeric', hour12: true
                            }).format(new Date(c.published));

                            commentDiv.innerHTML = `
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <strong>${c.author.displayName}</strong>
                            <p class="timestamp" style="margin: 0; font-size: 0.8em;">${pDate}</p>
                        </div>
                        <p style="margin-top: 8px;">${c.comment}</p>
                        ${buildCommentActions(c)}
                        `;

                            const deleteBtn = commentDiv.querySelector(".comment-delete-btn");

                            if (deleteBtn) {
                                deleteBtn.addEventListener("click", async () => {
                                    const deleted = await deleteComment(c.serial);
                                    if (deleted) {
                                        showToast("Comment deleted.", 2000);
                                        loadInteractions();
                                    } else {
                                        showToast("Failed to delete comment.");
                                    }
                                });
                            }

                            commentsList.appendChild(commentDiv);
                        }
                    } else {
                        commentsList.innerHTML = '<p id="noCommentsMsg" class="comments-empty">No comments yet. Be the first!</p>';
                    }
                }
            } catch (e) { console.error("Error loading interactions", e); }
        }

        // Submit Comment
        if (commentForm) {
            commentForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                const text = commentContent.value.trim();
                if (!text) return;

                const submitBtn = commentForm.querySelector("button[type=submit]");
                submitBtn.disabled = true;

                try {
                    const payload = {
                        entry: entry_id,
                        comment: text,
                        contentType: 'text/markdown'
                    };

                    const res = await fetch(`/api/authors/${authorSerial}/commented/`, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': token
                        },
                        body: JSON.stringify(payload)
                    });

                    if (res.ok) {
                        commentContent.value = "";
                        showToast("Comment Posted!", 2000);
                        loadInteractions(); // Reload to show the new comment
                    } else {
                        showToast("Failed to post comment.");
                    }
                } catch (e) {
                    console.error("Comment failed", e);
                } finally {
                    submitBtn.disabled = false;
                }
            });
        }

        // Initial load
        loadInteractions();
    }
}


class LiveSearch extends HTMLElement {
    connectedCallback() {
        // Create spotlight overlay
        const overlay = document.createElement('div');
        overlay.id = 'spotlight-overlay';
        overlay.style.cssText = `
            display: none;
            position: fixed;
            inset: 0;
            background: rgba(10, 10, 30, 0.7);
            backdrop-filter: blur(6px);
            -webkit-backdrop-filter: blur(6px);
            z-index: 99999;
            align-items: flex-start;
            justify-content: center;
            padding-top: 12vh;
        `;
        overlay.innerHTML = `
            <div id="spotlight-box" style="
                width: min(620px, 90vw);
                background: #1a1b2e;
                border: 1.5px solid rgba(255, 31, 125, 0.3);
                border-radius: 16px;
                box-shadow: 0 32px 80px rgba(0,0,0,0.5), 0 0 0 1px rgba(255,31,125,0.1);
                overflow: hidden;
            ">
                <div style="display: flex; align-items: center; gap: 12px; padding: 16px 20px; border-bottom: 1px solid rgba(255,255,255,0.06);">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="rgba(255,31,125,0.8)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink:0;">
                        <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
                    </svg>
                    <input id="spotlight-input" type="text" placeholder="Search people..." autocomplete="off" style="
                        flex: 1;
                        background: transparent;
                        border: none;
                        outline: none;
                        font-size: 1rem;
                        font-family: inherit;
                        color: #e8eaf6;
                        caret-color: #FF1F7D;
                        min-width: 0;
                        line-height: 1.5;
                        cursor: text;
                    ">
                    <kbd style="
                        font-size: 0.65rem;
                        color: rgba(255,255,255,0.3);
                        border: 1px solid rgba(255,255,255,0.1);
                        border-radius: 4px;
                        padding: 2px 6px;
                        font-family: inherit;
                        flex-shrink: 0;
                    ">ESC</kbd>
                </div>
                <div id="spotlight-results" style="max-height: 360px; overflow-y: auto; padding: 8px;"></div>
                <div style="padding: 10px 20px; border-top: 1px solid rgba(255,255,255,0.06); display: flex; gap: 16px;">
                    <span style="font-size: 0.65rem; color: rgba(255,255,255,0.25);">↑↓ navigate</span>
                    <span style="font-size: 0.65rem; color: rgba(255,255,255,0.25);">↵ open</span>
                    <span style="font-size: 0.65rem; color: rgba(255,255,255,0.25);">esc close</span>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);

        // Render the toggle button
        this.innerHTML = `
            <button id="search-toggle-btn" class="search-toggle-btn" title="Search (/)">
                <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="var(--secondary-color)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" class="search-icon">
                    <circle cx="11" cy="11" r="8"></circle>
                    <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
                </svg>
            </button>
        `;

        const toggleBtn = this.querySelector('#search-toggle-btn');
        const input = overlay.querySelector('#spotlight-input');
        const results = overlay.querySelector('#spotlight-results');
        let selectedIndex = -1;
        let currentResults = [];
        let debounceTimer;

        const open = () => {
            overlay.style.display = 'flex';
            input.value = '';
            results.innerHTML = `<p style="text-align:center; color: rgba(255,255,255,0.25); font-size:0.85rem; padding: 32px 0;">Start typing to search people...</p>`;
            selectedIndex = -1;
            currentResults = [];
            setTimeout(() => input.focus(), 50);
        };

        const close = () => {
            overlay.style.display = 'none';
            input.value = '';
        };

        const setSelected = (index) => {
            const items = results.querySelectorAll('.spotlight-item');
            items.forEach((el, i) => {
                el.style.background = i === index ? 'rgba(255,31,125,0.12)' : 'transparent';
                el.style.borderColor = i === index ? 'rgba(255,31,125,0.2)' : 'transparent';
            });
            selectedIndex = index;
        };

        const renderResults = (authors, query) => {
            if (authors.length === 0) {
                results.innerHTML = `<p style="text-align:center; color: rgba(255,255,255,0.25); font-size:0.85rem; padding: 32px 0;">No results for "${query}"</p>`;
                currentResults = [];
                return;
            }
            currentResults = authors;
            results.innerHTML = '';
            authors.forEach((author, i) => {
                const initial = author.displayName.charAt(0).toUpperCase();
                const highlighted = author.displayName.replace(
                    new RegExp(`(${query})`, 'gi'),
                    `<mark style="background:transparent; color:#FF1F7D; font-weight:700;">$1</mark>`
                );
                const item = document.createElement('a');
                item.href = `/authors/${author.serial}/`;
                item.className = 'spotlight-item';
                item.style.cssText = `
                    display: flex;
                    align-items: center;
                    gap: 12px;
                    padding: 10px 12px;
                    border-radius: 8px;
                    text-decoration: none;
                    border: 1px solid transparent;
                    transition: background 0.15s, border-color 0.15s;
                    cursor: pointer;
                `;
                item.innerHTML = `
                    <div style="width:36px; height:36px; border-radius:50%; background:rgba(255,31,125,0.12); border:1.5px solid rgba(255,31,125,0.25); display:flex; align-items:center; justify-content:center; font-weight:700; color:#FF1F7D; font-size:0.85rem; flex-shrink:0;">${initial}</div>
                    <div>
                        <div style="font-size:0.9rem; font-weight:600; color:#e8eaf6;">${highlighted}</div>
                    </div>
                    <svg style="margin-left:auto; flex-shrink:0;" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="rgba(255,255,255,0.2)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
                `;
                item.addEventListener('mouseenter', () => setSelected(i));
                results.appendChild(item);
            });
            setSelected(0);
        };

        input.addEventListener('input', () => {
            const query = input.value.trim();
            clearTimeout(debounceTimer);
            if (query.length < 2) {
                results.innerHTML = `<p style="text-align:center; color: rgba(255,255,255,0.25); font-size:0.85rem; padding: 32px 0;">Start typing to search people...</p>`;
                currentResults = [];
                return;
            }
            results.innerHTML = `<p style="text-align:center; color: rgba(255,255,255,0.25); font-size:0.85rem; padding: 32px 0;">Searching...</p>`;
            debounceTimer = setTimeout(async () => {
                try {
                    const res = await fetch(`/api/search/?q=${encodeURIComponent(query)}`);
                    const data = await res.json();
                    renderResults(data.results || [], query);
                } catch (e) {
                    results.innerHTML = `<p style="text-align:center; color:#ef4444; font-size:0.85rem; padding: 32px 0;">Search failed. Try again.</p>`;
                }
            }, 300);
        });

        input.addEventListener('keydown', (e) => {
            const items = results.querySelectorAll('.spotlight-item');
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                setSelected(Math.min(selectedIndex + 1, items.length - 1));
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setSelected(Math.max(selectedIndex - 1, 0));
            } else if (e.key === 'Enter' && selectedIndex >= 0 && items[selectedIndex]) {
                items[selectedIndex].click();
            } else if (e.key === 'Escape') {
                close();
            }
        });

        toggleBtn.addEventListener('click', open);

        overlay.addEventListener('click', (e) => {
            if (!overlay.querySelector('#spotlight-box').contains(e.target)) close();
        });

        // Global keyboard shortcut: press '/' to open
        document.addEventListener('keydown', (e) => {
            if (e.key === '/' && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
                e.preventDefault();
                open();
            }
            if (e.key === 'Escape') close();
        });
    }
}

class ConnectionsModal extends HTMLElement {
    // This component is for showing the followers and following lists on the profile page
    connectedCallback() {
        const authorSerial = this.dataset.author_serial;
        const followersBtnId = this.dataset.followers_btn;
        const followingBtnId = this.dataset.following_btn;

        this.innerHTML = `
            <div id="connections-overlay" class="modal-overlay" style="display: none; align-items: center; justify-content: center; z-index: 2000;">
                <div class="modal-box" style="width: 100%; max-width: 400px; max-height: 70vh; display: flex; flex-direction: column; padding: var(--space-6); background: var(--bg-surface); border-radius: 12px; box-shadow: var(--shadow-lg);">
                    
                    <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--gray-200); padding-bottom: var(--space-3); margin-bottom: var(--space-3);">
                        <h3 id="connections-title" style="margin: 0; font-size: 1.25rem; font-weight: 800; color: var(--gray-900);">Followers</h3>
                        <button id="connections-close" style="background: none; border: none; font-size: 1.5rem; color: var(--gray-500); cursor: pointer;">&times;</button>
                    </div>

                    <div id="connections-list" style="overflow-y: auto; flex-grow: 1; padding-right: var(--space-2);">
                        <p style="text-align: center; color: var(--gray-400); font-style: italic;">Loading...</p>
                    </div>
                </div>
            </div>
        `;

        const modal = this.querySelector("#connections-overlay");
        const closeBtn = this.querySelector("#connections-close");
        const listContainer = this.querySelector("#connections-list");
        const modalTitle = this.querySelector("#connections-title");

        const followersBtn = document.getElementById(followersBtnId);
        const followingBtn = document.getElementById(followingBtnId);

        const renderUsers = (users, emptyMessage) => {
            listContainer.innerHTML = "";

            if (!users || users.length === 0) {
                listContainer.innerHTML = `<p style="text-align: center; color: var(--gray-400); margin-top: var(--space-4);">${emptyMessage}</p>`;
                return;
            }

            users.forEach(user => {
                const link = document.createElement("a");
                link.href = user.web;
                link.style.cssText = "display: flex; align-items: center; gap: 12px; padding: 10px; text-decoration: none; color: var(--gray-900); border-bottom: 1px solid var(--gray-200); transition: background 0.2s; border-radius: 8px;";
                link.onmouseover = () => link.style.background = "var(--gray-100)";
                link.onmouseout = () => link.style.background = "transparent";

                const avatarHtml = user.profileImage
                    ? `<img src="${user.profileImage}" style="width: 40px; height: 40px; border-radius: 50%; object-fit: cover;">`
                    : `<div style="width: 40px; height: 40px; border-radius: 50%; background: var(--pink-muted); color: var(--pink); display: flex; align-items: center; justify-content: center; font-weight: bold;">${user.displayName.charAt(0).toUpperCase()}</div>`;

                link.innerHTML = `
                    ${avatarHtml}
                    <span style="font-weight: 600; font-size: 0.95rem;">${user.displayName}</span>
                `;
                listContainer.appendChild(link);
            });
        };

        // Event Listeners for the buttons
        if (followersBtn) {
            followersBtn.addEventListener("click", async (e) => {
                e.preventDefault();
                modalTitle.textContent = "Followers";
                listContainer.innerHTML = `<p style="text-align: center; color: var(--gray-400); margin-top: var(--space-4);">Loading...</p>`;
                modal.style.display = "flex";

                try {
                    const res = await fetch(`/api/authors/${authorSerial}/followers/`);
                    const data = await res.json();
                    renderUsers(data.followers, "No followers yet.");
                } catch (err) {
                    listContainer.innerHTML = `<p style="text-align: center; color: var(--danger);">Failed to load followers.</p>`;
                }
            });
        }

        if (followingBtn) {
            followingBtn.addEventListener("click", async (e) => {
                e.preventDefault();
                modalTitle.textContent = "Following";
                listContainer.innerHTML = `<p style="text-align: center; color: var(--gray-400); margin-top: var(--space-4);">Loading...</p>`;
                modal.style.display = "flex";

                try {
                    const res = await fetch(`/api/authors/${authorSerial}/following/`);
                    const data = await res.json();
                    renderUsers(data.items, "Not following anyone yet.");
                } catch (err) {
                    listContainer.innerHTML = `<p style="text-align: center; color: var(--danger);">Failed to load following.</p>`;
                }
            });
        }

        const closeModal = () => modal.style.display = "none";
        closeBtn.addEventListener("click", closeModal);
        modal.addEventListener("click", (e) => {
            if (e.target === modal) closeModal();
        });
    }
}


customElements.define("author-name", AuthorName);
customElements.define("follow-button", FollowButton);
customElements.define("like-button", LikeButton);
customElements.define("burger-menu", BurgerMenu);
customElements.define("comment-section", CommentSection);
customElements.define("live-search", LiveSearch);
customElements.define("connections-modal", ConnectionsModal);