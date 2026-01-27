[![Coverage](https://gitlab.cs.ut.ee/devops/teams/elk/kleddit/badges/main/coverage.svg?min_good=51&min_acceptable=50)](https://gitlab.cs.ut.ee/devops/teams/elk/kleddit)
# kleddit
Welcome to kleddit! This is basically our version of the application "Reddit". 
This project was made for the University of Tartu DevOps course.

[https://kleddit.kubernetes.devops.cs.ut.ee/](https://kleddit.kubernetes.devops.cs.ut.ee/)

## Authors
- Liilia Tõnisson
- Kadi Koppelmann
- Elerin Lõhmus

## High-level structure of the project

### Frontend
- HTML + TailwindCSS  
- JS 
- Users can sign up, log in, view posts  
- Authenticated users can:
  - Create new posts (text + optional image)
  - Upvote or downvote posts
  - Post anonymously
  - Make posts private so only they can view them

### Backend
- FastAPI application (`main.py`)  
- Features:
  - User authentication with JWT access and refresh tokens
  - Secure password storage using bcrypt
  - API endpoints for posts, voting, and toggling privacy
  - WebSocket support for broadcasting updates in real-time
  - Image upload and storage
  - Password change and account management
- Lifespan management with async PostgreSQL connection pool

### Tech stack

- Python  
- FastAPI
- Uvicorn (development server)  
- Jinja2 (templating engine)  
- TailwindCSS (via CDN)  
- HTML5  
- JavaScript (form validation, fetch API calls, error/success popups)
- File Handling: Standard Python libraries (os, json, pathlib)
- Concurrency Control: asyncpg, FastAPI async endpoints, WebSocket support
- Image Processing: Built-in file upload handling with UploadFile
- Testing: pytest with FastAPI TestClient
- Data Storage: Posts, votes, users, and refresh tokens stored in PostgreSQL tables
- Authentication: JWT (access + refresh tokens), bcrypt for password hashing
- Docker (containerization)
- Kubernetes (deployment/orchestration)
- Prometheus metrics (monitoring)
- cert-manager + Let’s Encrypt (automatic TLS)
- Longhorn PVC for persistent data storage
---

## API endpoints

This is a short summary of our FastAPI endpoints and what they do.
To try them out interactively visit https://kleddit.kubernetes.devops.cs.ut.ee/docs

### `GET /`
- Serves the main homepage with options to navigate to 1) read posts, 2) sign up, or 3) log in 
- Response: HTML template   

### `GET /posts`
- Displays all posts, sorted by newest first.
- Access token optional: if provided and valid, shows private posts for the authenticated user.
- Shows "make a post" form for the authenticated user
-   If access token expired and refresh token valid, issues new access token.
- Response: HTML template (`posts.html`)

### `POST /savedata`
**Form parameters:**
- `title: str`  
- `userpost: str`  
-   `is_anonymous: bool` (optional, defaults to `False`)
-   `image: UploadFile` 

Requires authentication. Handles post saving, optional text or image, anonymous posting. 
Returns: `RedirectResponse("/posts")`  

### `POST /toggle_privacy/{post_id}`
- Path parameters: 
- `post_id: str`  
- Body parameters: 
- `is_private: bool` 

Changes a post's privacy status (public/private). Only the post's author can modify.  
Returns: JSON response

### `POST /vote/{post_id}/{vote_type}`
- Path parameters: 
- `post_id: str`
- `vote_type: str ("upvote" or "downvote")`
**Returns JSON response:**
```json
{
  "success": true,
  "upvotes": 2,
  "downvotes": 0
}
```
### `GET /signup`
-   Displays the sign-up form (`signup.html`).
-   Response: HTML template.
 
### `POST /signup`
- Form parameters: 
- `username: str`
- `password: str`
Registers a new user, validates password strength before.  
Returns: `RedirectResponse("/login")` on success, or `signup.html` with error message if username already taken.

### `GET /login`
-   Displays the login form (`login.html`).
-   Response: HTML template.

### `POST /login`
- Form parameters: 
- `username: str`
- `password: str`
Authenticates the user, issues access and refresh tokens, sets cookies.  
Returns: `RedirectResponse("/posts")`where the authenticated user sees the "make a new post" form and sees also all the posts. 

### `GET/logout`
-   Logs out the user by deleting refresh token from the database and clearing cookies.
-   Returns: `RedirectResponse("/")`

### `GET/changepw`
-   Displays the password change form (`changepw.html`). 
-   Requires valid access token or refresh token to reissue access token.
-   Redirects to `/login` if not authenticated.

### `POST/changepw`
**Form parameters:**
-   `current_password: str`
-   `new_password: str` 
-   `confirm_password: str`
Changes the user's password after verifying the current password and validating the new password.
Returns: changepw.html with success or error messages.

### `GET /healthz`
**Liveness Endpoint**

- Extremely lightweight and dependency-free
- Returns HTTP 200 OK as long as the application process is alive
- Does not connect to the database


### `GET /readyz`
**Readiness Endpoint**

- Checks if the PostgreSQL connection pool is ready
- Executes a minimal DB query (`SELECT 1`)

**Returns:**
- **200 OK** → Application is ready to accept traffic
- **503 NOT READY** → Database connection failed
  - Detail: `"not ready"`


### `GET /metrics`
**Prometheus Metrics Endpoint**

- Exposes application metrics in Prometheus format
- Content-Type: `text/plain; version=0.0.4; charset=utf-8`

**Metrics Tracked:**
- Request count by method and endpoint
- Request latency by method and endpoint
- Error count by method and endpoint

---

### **Utility functions**

-   `save_uploaded_image(image, post_id)` → saves an uploaded image and returns its URL.
-   `create_access_token(user_id, username)` → generates short-lived JWT.
-   `create_refresh_token()` → generates a long-lived refresh token.
-   `save_refresh_token(user_id, token)` → stores refresh token in DB.
-   `verify_refresh_token(token)` → validates refresh token and returns user ID.
-   `delete_refresh_token(token)` → removes refresh token from DB.
-   `get_current_user(token)` → extracts username and token validity.

## Function signatures (FastAPI endpoints)

@app.get("/")
async def root(request: Request) -> TemplateResponse

@app.get("/posts")
async def posts_page(
    request: Request,
    token: Optional[str] = Cookie(None),
    refresh_token: Optional[str] = Cookie(None),
) -> TemplateResponse

@app.post("/savedata")
async def save_data(
    title: str = Form(...),
    userpost: str = Form(...),
    is_anonymous: bool = Form(False),
    image: UploadFile = File(None),
    token: Optional[str] = Cookie(None),
) -> RedirectResponse

@app.post("/toggle_privacy/{post_id}")
async def toggle_privacy(
    post_id: str,
    token: Optional[str] = Cookie(None),
    body: dict = Body(...),
) -> JSONResponse

@app.post("/vote/{post_id}/{vote_type}")
async def vote(post_id: str, vote_type: str) -> JSONResponse

@app.get("/signup")
async def signup_form(request: Request, token: Optional[str] = Cookie(None)) -> TemplateResponse

@app.post("/signup")
async def signup(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
) -> TemplateResponse | RedirectResponse

@app.get("/login")
async def login_form(request: Request, token: Optional[str] = Cookie(None)) -> TemplateResponse

@app.post("/login")
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
) -> RedirectResponse

@app.get("/logout")
async def logout(refresh_token: Optional[str] = Cookie(None)) -> RedirectResponse

@app.get("/changepw")
async def change_password_form(
    request: Request,
    token: Optional[str] = Cookie(None),
    refresh_token: Optional[str] = Cookie(None),
) -> TemplateResponse | RedirectResponse

@app.post("/changepw")
async def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    token: Optional[str] = Cookie(None),
    refresh_token: Optional[str] = Cookie(None),
) -> TemplateResponse | RedirectResponse


## Development workflow.

#### How to setup this project locally
- Create a Python virtual environment, for example with the following command:
``` python3 -m venv env ```
- Activate the virtual environment and install project dependencies, using the command:
``` pip install -r requirements.txt ```
- Get the app running using uvicorn (the --reload parameter allows for hot-reloading):
``` uvicorn main:app --reload ```
- The app should now be accessible via a web browser, by typing in the address: localhost:8000

### How to build the app on a VM
- Install ansible on your local machine and clone the project repository
- Add the VM information (IP-address) into the ```ansible/inventory/hosts``` file
- Open a terminal inside of the project's ansible folder and run ```ànsible-playbook -i inventory/hosts playbook_vmsetup.yml --ask-vaut-pass```
- Supply the correct vault password to ansible and the script should run without problems
- Afterwards, the app should be accessible at ```kleddit.cloud.ut.ee``` via a web browser

### App deployments
- When a new merge is made to the main branch the CI/CD pipeline builds a new docker image with the tag "latest" and adds it to the gitlab container registry using ```buildah```
- After that, a deploy stage deploys the new app to kubernetes using Kustomize templates
- There are two separate stages, one for deploying to staging and one for deployments to production
- Both deployments feature automatic rollbacks in case of failure
- Production deployment needs the staging deployment to be successful to start

## Use of AI

AI (ChatGPT, Claude, Copilot etc) was used for:

- Troubleshooting
- Designing the documentation structure
- Fixing small bugs
- All AI-generated code was manually reviewed and adapted to project needs.

## Pipeline documentation

#### Pipeline details
- Our gitlab CI/CD pipeline has 8 stages: formatting, linting, test, build, check, deploy, security and hello.
- The first 3 stages of the pipeline are run on every push to the repository, 
the build, check, deploy, hello stages and part of the security stage are run only on merges to main.
- The pipeline checks formatting with Black (.py files) and Prettier (.html and .css files) (does not reformat the code), 
does linting with pylint (10/10 score required to pass) and runs unit tests using pytest.
- In the test stage, backend test coverage for the coverage badge is also calculated.
- If any of these stages fail, the pipeline fails.
- To avoid pipeline failures, run the commands ```black .```, ```prettier --write "**/*.{html,css}"```,
 ```pylint **/*.py``` and ```pytest``` locally
and fix any issues that arise, before pushing to remote.
- The pipeline also runs a SAST (run in test stage) and DAST scan (run in security), which generate reports, 
that are used to identify and fix security weaknesses, before accepting a merge request
- The security stage also runs gitleaks to find possible leaks of sensitive information
- The build stage builds a new container image and pushes it to the gitlab registry using ```buildah```
- The check stage uses Trivy, to check for issues in the build. It skips issues that have not been fixed yet.
- The deploy stage deploys the application to kubernetes in two stages using Kustomize templates,
the first stage deploys to staging and if it is successful, a deployment to production is also made

## Image storage

-   User-uploaded images are stored inside the backend container under the directory (/app/src/uploads) , which is backed by a Persistent Volume Claim (PVC). This ensures that uploaded files remain intact even if the Pod restarts or moves to another node.
-   Filenames are generated using the **post ID** (`uuid4`) plus the original file extension.
-   The **image URL** (`/uploads/<post_id>.<ext>`) is stored in the `posts` table in PostgreSQL.
-   FastAPI’s **`StaticFiles` mount** serves the files, so they can be accessed directly in the browser using the URL.
-   The function `save_uploaded_image` handles:
    -   Checking the file extension is allowed (`.png`, `.jpg`, `.jpeg`, `.gif`)
    -   Writing the uploaded file to disk
    -  Returning the URL for database storage in PostgreSQL

## Authentication
### 1. User data storage

-   All user accounts (username and password hash) are stored in the **PostgreSQL** database  
-   Passwords are hashed using **bcrypt**, which generates a **unique salt** for each password before hashing.
-   The resulting **salted hash** is stored in the database, ensuring that even identical passwords produce different hashes for enhanced security.

### 2. JWT-based authentication
-   Kleddit uses **JWT (JSON Web Tokens)** for authentication.
-   There are two types of tokens:
    1.  **Access token** – short-lived, used to authorize requests (expires in `ACCESS_TOKEN_EXPIRE_MINUTES`).
    2.  **Refresh token** – long-lived, stored in the database, used to get a new access token when it expires (expires in `REFRESH_TOKEN_EXPIRE_DAYS`).

### 3. Login process

1.  User submits **username and password**.
2.  Backend checks if the username exists and verifies the password using bcrypt.
3.  If valid:
    -   Generates a **new access token** containing:
        -   `sub` → user ID
        -   `username`
        -   `exp` → expiration timestamp
        -   `type` → `"access"`
    -   Generates a **new refresh token** (random secure string) and stores it in the database with an expiry date.
4.  Both tokens are returned in **HTTP-only cookies**:
    -   `token` → access token
    -   `refresh_token` → refresh token

### 4. Request authentication
1.  For each request that requires authentication:
    -   The backend reads the **access token** from the cookie.
    -   If the token is **valid**, the user is considered authenticated.
    -   If the token is **expired**, the backend checks the **refresh token**:
        -   If the refresh token is valid, a **new access token** is generated and set in the cookie.
        -   If the refresh token is expired or invalid, the user is considered unauthenticated.
### 5. Refresh token management
-   Refresh tokens are stored in the database with their expiry date.
-   When a refresh token is used:
    1.  It is **verified against the database**.
    2.  If expired, it is deleted from the database.
    3.  If valid, it allows creation of a **new access token** without requiring the user to log in again.
  
### 6. Logout
-   Refresh token is deleted from the database.
-   Both cookies (`token` and `refresh_token`) are cleared from the client.
### 7. Accessing protected content

-   Pages like `/posts`, `/savedata`, `/changepw` check for a **valid access token**.
-   If access token is expired, backend tries to **refresh it** using the refresh token.
-   Only authenticated users can create posts, upvote or downvote or change passwords.
-   Access to private posts is limited to the **author of the post**.

## Security

- The application has been tested against simple XSS attacks
- XSS vulnerabilies are mitigated by using jinja2 templates, which escape all user input
- All form inputs are also immediately converted to plaintext strings so they cannot be run as html commands
- All builds are checked for issues using Trivy
- The repository does not contain plaintext variables, everything is done using either Kubernetes secrets or Gitlab CI/CD variables

## Real Time updates 

- Kleddit is a live application where visitors are actively notified of new posts other users have created. 
- This is possible with Server Sent Events (SSE) endpoint which lets the client know if there's anything new posted. 
- Client establishes long polling connection to the backend with a long timeout while waiting for backend to send a reply. 
- If backend has any updates it will send a response with details about new posts, this data then gets displayed on the frontend. 
- If the long polling session expires, client establishes new one automatically.

## Database

This applicaiton utilizes PostgreSQL, which is a real-time database system. It's one of the most popular choices when it comes to selecting databases due to it being open source, easy to configure and manage and easy to find documentation online. This particular database offers schemas for tables, ability to have near instant data consistency and pessimistic locking which are really important for a real time application where data needs to be quickly updated and quickly refreshed without sacrificing consistency.
### Kleddit Database Schema Overview

1.  **Schema & permissions**
    -   `kleddit` schema created and assigned to `kleddit_user` with full privileges on tables and sequences.
2.  **Users table (`kleddit.users`)**
    -   Stores `id`, `username`, `password_hash` (bcrypt + salt), `created_at`.
    -   Contains all registered accounts.
3.  **Posts table (`kleddit.posts`)**
    -   Stores post content, `image_url`, vote counts, flags (`is_anonymous`, `is_private`), `user_id` (FK), and `created_at`.
    -   Indexes on `(user_id, is_private)` and `created_at DESC`.
4.  **Refresh tokens table (`kleddit.refresh_tokens`)**
    -   Stores `user_id` (FK), `token`, `expires_at`, `created_at`.
    -   Indexes on `token` and `expires_at`.
5.  **Votes table (`kleddit.votes`)**
    -   Stores `user_id` (FK), `post_id` (FK), `vote_type`, timestamps.
    -   Unique `(user_id, post_id)` ensures one vote per user per post.
6.  **Notes**
    -   Private posts filtered by `user_id` + `is_private`.
    -   Indexes improve queries on posts, votes, and tokens.

## Private posts

### Private Posts Logic
**Post creation**
  -   User can choose `is_private=True` when creating a post.
 -   The `is_private` flag is saved in the database along with the post and the `user_id` of the author.
**Fetching posts**
  -   When the posts page is loaded:
        -   All posts are retrieved from the database.
        -   The backend checks if the user is authenticated and gets their `user_id`.
**Filtering posts**
 -   For **authenticated users**:
                -   Public posts (`is_private=False`) are shown to everyone.
                    -   Private posts (`is_private=True`) are only shown if `user_id` matches the current user.
  -   For **unauthenticated users**:
                -   Only public posts (`is_private=False`) are shown.
            
**Toggling privacy**
  -   Users can change a post’s privacy via `/toggle_privacy/{post_id}`.
-   Backend ensures **only the author** can change the `is_private` flag.

## Server configuration

Kleddit is hosted on Kubernetes cluster. This application runs in a container that is exposed using a Service and an Ingress objects. Nginx discovers those objects and serves the correct container according to the routing rules, certificate is managed by cert-manager

Currently, Kleddit only has production environment that's accessible on the public internet.

- `https://kleddit.kubernetes.devops.cs.ut.ee/`

# Container image build process

Gitlab pipeline triggers a build of the container on every push to main branch. Every new container gets tagged with "latest" label and then pushed to the container registry using `buildah` tool to build, tag and push the image.

## Deployment to Kubernetes

Kubernetes receives information about new image being available in the registry, the deployment resources is set to always pull latest image from the registry. When new version is available new container gets created that replaces the old one using rolling update. The new container is given time to start before taking over the old one. All of the kubernetes manifests are found in the `k8s` folder. Images are available from the gitlab registry and are accessed via a deploy token that kubernetes has.

### Kustomize Structure

The Kubernetes manifests are organized using **Kustomize** with base and overlay pattern:

```
k8s/
├── base/                    # Common manifests for all environments
│   ├── cicd-rbac.yml        # Managed separately by admins (not in CI/CD)
│   ├── backend-deployment.yml
│   ├── backend-service.yml
│   ├── backend-pvc.yml
│   ├── backend-autoscaling.yml
│   ├── backend-networkpolicy.yml
│   ├── kleddit-config.yml
│   ├── ingress.yml
│   └── postgres/
│       ├── postgres-statefulset.yml
│       ├── postgres-service.yml
│       ├── postgres-networkpolicy.yml
│       └── initdb-configmap.yml
└── overlays/
    ├── staging/             # Staging-specific configuration
    │   └── kustomization.yaml
    └── prod/                # Production-specific configuration
        └── kustomization.yaml
```

**Note on RBAC:** The CI/CD ServiceAccount, Role, and RoleBinding are **not** included in the Kustomize deployment because a ServiceAccount cannot modify its own permissions. These RBAC resources must be applied separately by a cluster administrator:

```bash
# Apply RBAC for staging (one-time setup by admin)
kubectl apply -f k8s/cicd-rbac-staging.yml

# Apply RBAC for production (one-time setup by admin)
kubectl apply -f k8s/cicd-rbac-prod.yml
```

The RBAC grants the CI/CD ServiceAccount permissions to manage:
- Deployments, StatefulSets, Services, ConfigMaps, Secrets, PVCs
- Ingresses, NetworkPolicies
- KEDA ScaledObjects (for autoscaling)

**Deploy to staging:**
```bash
kubectl apply -k k8s/overlays/staging
```

**Deploy to production:**
```bash
kubectl apply -k k8s/overlays/prod
```

**Preview generated manifests:**
```bash
kubectl kustomize k8s/overlays/staging
```

The overlay patches environment-specific values like namespace, ingress hostname, and autoscaling parameters.

## Kubernetes architecture

Cluster uses multi-tenant hosting model where ELK team is assigned own namespace which holds kleddit application and it's database. There are shared components such as Nginx ingress controller and cert-manager that are centrally managed. The main Kleddit application is a Deployment with rolling update and postgresql is a stateful set applcation.

Traffic flow
```
Internet -> Etais public load balancer -> Nginx Ingress -> Kleddit Service -> Kleddit Pod -> Kleddit container
```

## High Availability and Node Failure Protection

The backend deployment uses **pod anti-affinity** and **topology spread constraints** to ensure pods are distributed across different nodes. When multiple replicas are running (via KEDA autoscaling), they will be spread across nodes so a single node failure won't take down the application.

Configuration in `k8s/backend-deployment.yml`:
```yaml
affinity:
  podAntiAffinity:
    preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 100
        podAffinityTerm:
          labelSelector:
            matchExpressions:
              - key: app
                operator: In
                values: [kleddit-backend]
          topologyKey: kubernetes.io/hostname

topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: ScheduleAnyway
    labelSelector:
      matchLabels:
        app: kleddit-backend
```

How to Demonstrate:

After deploying these changes, you can demonstrate the configuration by:

1. View current pod distribution across nodes `kubectl get pods -n elk-staging -o wide`
2. The two backend pods should be on different nodes (if available)
3. To test node failure resilience:
  kubectl delete pod <backend-pod-name> -n elk-staging
  kubectl get pods -n elk-staging -o wide -w

  The configuration ensures that if a single node fails, at least one backend pod remains running on another node, keeping your application online.

## Autoscaling

The backend uses **KEDA (Kubernetes Event Driven Autoscaling)** to automatically scale based on HTTP request rate from Prometheus metrics.

**Metric Used:** `http_requests_total` - tracks all HTTP requests to the backend application

**How it works:**
- Starts with 1 replica at low traffic
- Scales up when request rate exceeds 2 req/s
- Can scale up to 5 replicas maximum
- Scales down after 30 seconds of low traffic

**Demonstration:**

Generate load to trigger autoscaling:
```bash
kubectl get pods -n elk-staging -w

while true; do curl -s https://kleddit.kubernetes.devops.cs.ut.ee/ > /dev/null; done

kubectl get scaledobject -n elk-staging
kubectl describe scaledobject kleddit-backend-scaler -n elk-staging
```

Within 15-30 seconds of sustained traffic there additional pods being created

## Stateless Application Design

Kleddit is designed as a **stateless application**, ready for horizontal scaling and chaos engineering. All state is externalized:

| State Type | Storage Location | Implementation |
|------------|------------------|----------------|
| **Files/Images** | ReadWriteMany PVC (Longhorn) | `backend-uploads-pvc` with RWX access mode allows multiple pods to share uploaded files |
| **Data** | PostgreSQL database | All posts, users, votes stored in `kleddit` schema |
| **Sessions** | PostgreSQL database | Refresh tokens stored in `kleddit.refresh_tokens` table |
| **WebSocket Connections** | In-memory (ephemeral) | Active WebSocket connections are per-pod; clients auto-reconnect on pod failure |

- Any backend pod can handle any request - no sticky sessions needed
- Pods can be killed/restarted without losing state
- Horizontal autoscaling works seamlessly
- Ready for chaos engineering - random pod failures won't affect user experience

**How to verify:**
```bash
kubectl delete pod -n elk-staging -l app=kleddit-backend --field-selector status.phase=Running
```

then check in k9s to see if new pod is being spun up

## Configuration management

The following variables are stored in the Kleddit ConfigMap
```yaml
  JWT_ALGORITHM: "HS256"
  ACCESS_TOKEN_EXPIRE_MINUTES: "15"
  REFRESH_TOKEN_EXPIRE_DAYS: "30"
  ALLOWED_EXTENSIONS: ".png,.jpg,.jpeg,.gif"
```

There's also a Secret resource storing things such as JWT token secret and database credentials. To access the secret you need to have direct access to the cluster and updates happen locally to get current secret values run
`kubectl get secret/kleddit-env -o yaml -n elk-staging`

the values should look something like this
```yaml
  DATABASE_URL: ****
  JWT_SECRET: ****
  POSTGRES_DB: ***
  POSTGRES_PASSWORD: ****
  POSTGRES_USER: ****
```

## Health and Readiness checks

Application exposes 2 endpoints `/readyz` and `/healthz` which tell the control panel whether appplication is ready to start accepting traffic and whether it is still alive. Readiness endpoint checks the connection with the database to see if it can be succesfully established before returning OK status

The probes call the endpoints created in the application:
```yaml
livenessProbe:
  httpGet:
    path: /healthz
    port: 8000
  initialDelaySeconds: 5
  periodSeconds: 10

readinessProbe:
  httpGet:
    path: /readyz
    port: 8000
  initialDelaySeconds: 5
  periodSeconds: 10
```


### Check Probe Status in Kubernetes
```bash
kubectl describe pod <backend-pod>
```
```bash
https://kleddit.kubernetes.devops.cs.ut.ee/docs
```

### Overview

| Component | Purpose | Behavior |
|-----------|---------|----------|
| `/healthz` | Liveness | Returns 200 if app is running |
| `/readyz` | Readiness | Returns 200 if database is reachable |
| LivenessProbe | Restart crashed pods | Calls `/healthz` |
| ReadinessProbe | Controls traffic flow | Calls `/readyz` |
| Testing | Validate endpoints | curl locally, inside pod, via ingress |

## Metrics

Metrics are being scraped by Prometheus using service discovery by setting annotations on the `backend-service.yaml` Service object. The application exposes `/metrics` endpoint on port `9000`

The collected metrics are
```python
# HTTP request metrics
REQUEST_COUNT = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "endpoint"]
)

ERROR_COUNT = Counter("http_errors_total", "Total HTTP errors", ["method", "endpoint"])

REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds", "Latency of HTTP requests", ["method", "endpoint"]
)

# Application-level metrics
POST_COUNT = Counter("posts_created_total", "Total number of posts created")

USER_COUNT = Counter("users_registered_total", "Total number of registered users")

# WebSocket metrics
WEBSOCKET_CONNECTIONS = Gauge(
    "websocket_connections_active", "Number of active WebSocket connections"
)
```

Metrics are visualized using Grafana and can be found on this [dashboard](https://monitoring.kubernetes.devops.cs.ut.ee/d/fc5fflm/kleddit-application-monitoring?orgId=1&from=now-30m&to=now&timezone=browser&refresh=30s)


# Storage

## Data persistence:

| Component              | How is persistency guaranteed                              | Logic                                                           |
|------------------------|--------------------------------------------------------------|------------------------------------------------------------------|
| **PostgreSQL StatefulSet** | Stores data on a Longhorn PVC instead of inside the Pod      | Pod restarts → same disk is reattached → DB files remain         |
| **InitDB ConfigMap**   | Schema is created only when the PVC is empty                 | First start → run `init.sql`; future restarts → skip             |
| **Backend Uploads PVC**| User images stored outside the Pod on a PVC                 | Pod restarts → same uploads volume returns → files remain        |

#### 1. PostgreSQL StatefulSet (Persistent Database Storage)

- The PostgreSQL database runs in a dedicated **StatefulSet**:
- Ensures stable Pod names (`postgres-0`)
- Automatically binds a persistent volume that survives Pod restarts
- Guarantees data durability and consistent identity

#### Logic

- PostgreSQL writes all data into `/var/lib/postgresql/data/pgdata`.
- This directory is backed by a **Longhorn PVC**.
- When the Pod disappears, the **PVC stays**.
- When the Pod comes back, it **mounts the same PVC**.
- PostgreSQL finds the existing data folder → data remains exactly as it was.

#### 2. DB ConfigMap (Automatic Database Initialization)

- We need the database to have tables when it first starts. The InitDB ConfigMap contains an SQL script (init.sql) that creates these tables, it is run only the very first time PostgreSQL starts, not every time it restarts.

#### Logic

- On first startup, the PVC has no data → PostgreSQL runs `init.sql`.
- The script creates the schema, tables, indexes, and sets up the user.
- The generated database files are written to the PVC.
- On all future restarts, PostgreSQL detects existing files → skips initialization and preserves all data.

#### 3. Backend Uploads PVC (Persistent Image Storage)

- Users upload images (JPEG, JPG, PNG, GIF).
- Normally, anything stored inside a container is deleted when the Pod restarts.
- To avoid losing user uploads, the backend uses a dedicated persistent volume: backend-uploads-pvc.
- This PVC is mounted inside the backend container at:
  - `/app/src/uploads`

#### Logic

- Backend writes uploaded files to `/app/src/uploads`.
- This directory is backed by a **Longhorn PVC**.
- When the Pod restarts or moves to another node, Kubernetes **reattaches the same PVC** to the new Pod.
- The uploads folder still contains all previously stored files → **user images never disappear**.
