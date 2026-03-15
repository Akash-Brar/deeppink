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
            const res = await fetch(`/api/authors/${foreign_author_serial}/inbox/`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
                body: JSON.stringify({ type: "follow" })
            });
            if (res.ok) setStatus('Unsend Request');
            else console.error(`Error sending follow request to ${foreign_author_id}. Status: ${res.status}`);
        };

        const onUnfollow = async () => {
            const res = await fetch(`/api/authors/${author_serial}/following/${encodeURIComponent(foreign_author_id)}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) setStatus('Follow');
            else console.error(`Error unfollowing ${foreign_author_id}. Status: ${res.status}`);
        };

        const onUnsendRequest = async () => {
            // Delete an outbound follow request
            const res = await fetch(`/api/authors/${author_serial}/follow_requests/${encodeURIComponent(foreign_author_id)}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) {
                // They may still be following us even after we cancel our request
                const theyFollowUs = await checkIfTheyFollowUs();
                setStatus(theyFollowUs ? 'Follow Back' : 'Follow');
            } else {
                console.error(`Error unsending follow request to ${foreign_author_id}. Status: ${res.status}`);
            }
        };

        // Helper to check if we are currently following the profile author person
        const checkIfFollowing = async () => {
            const res = await fetch(`/api/authors/${author_serial}/following/${encodeURIComponent(foreign_author_id)}`);
            return res.ok; // 200 = following, 404 = not following
        };

        // Helper to check if  the profile author person is currently following us
        const checkIfTheyFollowUs = async () => {
            const res = await fetch(`/api/authors/${foreign_author_serial}/following/${encodeURIComponent(author_data.id)}`);
            return res.ok; // 200 = they follow us, 404 = they don't
        };

        const onAccept = async () => {
            const res = await fetch(`/api/authors/${author_serial}/followers/${encodeURIComponent(foreign_author_id)}`, {
                method: 'PUT',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) {
                const weFollowThem = await checkIfFollowing();
                setStatus(weFollowThem ? 'Friends' : 'Follow Back');
            } else {
                console.error(`Error accepting follow request from ${foreign_author_id}. Status: ${res.status}`);
            }
        };

        const onDeny = async () => {
            const res = await fetch(`/api/authors/${author_serial}/followers/${encodeURIComponent(foreign_author_id)}`, {
                method: 'DELETE',
                headers: { 'X-CSRFToken': token }
            });
            if (res.ok) {
                const weFollowThem = await checkIfFollowing();
                setStatus(weFollowThem ? 'Unfollow' : 'Follow');
            } else {
                console.error(`Error denying follow request from ${foreign_author_id}. Status: ${res.status}`);
            }
        };

        this.render = () => {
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
            } else if (status === 'Friends') {
                this.innerHTML = `<button class="btn follow-button btn-muted" disabled>Friends ✓</button>`;
            } else {
                const label = status || 'Follow';
                this.innerHTML = `<button class="btn follow-button${status === 'Unfollow' || status === 'Unsend Request' ? ' btn-muted' : ''}">${label}</button>`;
                const handler = {
                    'Follow': onFollow,
                    'Follow Back': onFollow,
                    'Unfollow': onUnfollow,
                    'Unsend Request': onUnsendRequest,
                }[status] ?? onFollow;
                this.querySelector('.follow-button').addEventListener('click', handler);
            }
        };

        this.render();
    }
}


class LikeButton extends HTMLElement {
    // Requires passing csrf-token and object url

    connectedCallback() {
        const url = this.dataset.url;
        const token = document.body.dataset.csrf_token;
        const serial = document.body.dataset.serial;

        this.innerHTML = `
            <button id="likeBtn" class="btn like-btn">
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
        
        // Load Likes
        const likes = async function() {
            const likesRes = await fetch(
                `${url}/likes/?page=1&size=50`,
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
            else if (likesRes.status == 401) {
                likeBtn.classList.add('liked');
                likeBtn.title = "Log in to like";
            }
        }

          // Check if we have liked
        const liked = async function() {
            const likedRes = await fetch(
                `${url}/likes/${serial}`,
                {
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': token
                    }
                }
            );
            if (likedRes.ok) {
                if (likedRes.status == 204 && likeBtn) likeBtn.classList.add('liked');
            } else if (likedRes.status == 401) {
                likeBtn.classList.add('liked');
                likeBtn.title = "Log in to like";
            }
            else if (likedRes.status == 404) console.error("Couldn't find entry.");
        }

        try {
            likes();
            liked();
        } catch (error) {
            console.error("Like failed to send:", error);
        }

        likeBtn.addEventListener("click", async () => {
             if (likeBtn.classList.contains('liked')) return;
             try {
               const payload = {
                 type: "like",
                 object_url: url
               };
               const res = await fetch(`/api/authors/${serial}/inbox/`, {
                 method: 'POST',
                 headers: {
                   'Content-Type': 'application/json',
                   'X-CSRFToken': token
                 },
                 body: JSON.stringify(payload)
               });
               
               if(res.ok) {
                 likeCountEl.textContent = `${parseInt(likeCountEl.textContent.replace(/[()]/g, '')) + 1}`;
                 likeBtn.classList.add("liked");
               }
             } catch(e) { console.error("Like failed", e); }
             finally { likeBtn.disabled = false; }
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

        this.innerHTML = `
            <div style="display: flex; justify-content: center; margin: var(--space-4) 0;">
                <button id="toggleCommentsBtn" class="btn btn-muted">Show Comments</button>
            </div>
            <div id="commentsArea" style="display: none;">
                <h3><span id="commentCount">0</span> Comments</h3>
                <form id="commentForm" class="comment-form">
                <textarea id="commentContent" class="comment-textarea" rows="3" placeholder="Write a comment..." required></textarea>
                <br>
                <button type="submit" class="btn">Post Comment</button>
                </form>
                <br>
                ${
                    authenticated === 'True' ?
                    `<div id="commentsList" class="comments-list">
                        <!-- Comments will be injected here -->
                        <p id="noCommentsMsg" class="comments-empty">No comments yet. Be the first!</p>
                    </div>`
                    :
                    `<p class="comment-login-msg">You must be logged in to post a comment.</p>`  
                }
            </div>
        `;

        const commentsList = this.querySelector("#commentsList");
        const commentCountEl = this.querySelector("#commentCount");
        const noCommentsMsg = this.querySelector("#noCommentsMsg");
        const commentForm = this.querySelector("#commentForm");
        const commentContent = this.querySelector("#commentContent");
        const commentStatus = this.querySelector("#commentStatus");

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
        const entryId = this.dataset.entry_id;
        const entrySerial = this.dataset.entry_serial;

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
                    commentsData.src.forEach(c => {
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
                        `;
                        commentsList.appendChild(commentDiv);
                    });
                }
                }
            } catch(e) { console.error("Error loading interactions", e); }
        }
        
        // Submit Comment
        if (commentForm) {
            commentForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                const text = commentContent.value.trim();
                if(!text) return;
                
                const submitBtn = commentForm.querySelector("button[type=submit]");
                submitBtn.disabled = true;
                commentStatus.textContent = "Posting...";
                
                try {
                    const payload = {
                        type: "comment",
                        summary: text,
                        object_url: entryId
                    };
                    
                    const res = await fetch(`/api/authors/${authorSerial}/inbox/`, {
                        method: 'POST',
                        headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': token
                        },
                        body: JSON.stringify(payload)
                    });
                    
                    commentStatus.textContent = "";
                    if(res.ok) {
                        commentContent.value = "";
                        showToast("Comment Posted!", 2000);
                        setTimeout(() => commentStatus.textContent = "", 2000);
                        loadInteractions(); // Reload to show the new comment
                    } else {
                        showToast("Failed to post comment.");
                    }
                } catch(e) {
                    console.error("Comment failed", e);
                    commentStatus.textContent = "Error posting comment.";
                } finally {
                    submitBtn.disabled = false;
                }
            });
        }
        
        // Initial load
        loadInteractions();
    }
}

customElements.define("author-name", AuthorName);
customElements.define("follow-button", FollowButton);
customElements.define("like-button", LikeButton);
customElements.define("burger-menu", BurgerMenu);
customElements.define("comment-section", CommentSection);