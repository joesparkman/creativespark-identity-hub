# CreativeSpark Architecture (9x16 Vertical View)

```mermaid
graph TD
    A["🖥️ Frontend Client<br/>config.js + index.html<br/>HMAC Token Auth<br/>5 min TTL"]
    
    B["📱 User Actions<br/>1. INIT_SESSION<br/>2. UPLOAD_ID<br/>3. UPLOAD<br/>4. STATUS"]
    
    C["🔒 AWS Secrets Manager<br/>creativespark/auth-token"]
    
    D["🛡️ WAF v2 Web ACL<br/>Rate Limit: 1200 req/5m per IP<br/>Common Rule Set<br/>Known Bad Inputs"]
    
    E["🚪 API Gateway<br/>POST /upload<br/>Throttle: 40 burst, 20 req/s<br/>CORS: app.joesparkman.com"]
    
    F["🔧 Upload Subservice Lambda<br/>cs-upload-subservice<br/>Python 3.13"]
    
    G["Validate Session Token<br/>via HMAC-SHA256"]
    
    H["Validate User ID<br/>Regex: ^[a-zA-Z0-9_-]{3,64}$"]
    
    I["📦 Amazon S3<br/>Encrypted Bucket<br/>AES256"]
    
    J["ID Image<br/>Base64 → PNG"]
    
    K["Selfie Image<br/>Base64 → PNG<br/>Triggers Async Worker"]
    
    L["⚡ DynamoDB<br/>creativespark-onboarding-users<br/>Primary Key: UserId"]
    
    M["🔄 Update Status<br/>PENDING"]
    
    N["📤 Async Invoke<br/>cs-verify-worker"]
    
    O["🔍 Verify Worker Lambda<br/>cs-verify-worker<br/>Python 3.13<br/>Background Job"]
    
    P["🤖 Amazon Rekognition<br/>CompareFaces API<br/>Similarity Threshold: 70%"]
    
    Q["📊 Compare Results<br/>FaceMatches<br/>Similarity Score"]
    
    R["✅ Write to DynamoDB<br/>VerificationStatus<br/>SimilarityScore<br/>Timestamp"]
    
    S["📱 Frontend Polls STATUS<br/>Returns:<br/>- VERIFIED / NOT_VERIFIED / ERROR<br/>- Similarity Score"]

    A --> B
    B --> C
    B --> D
    D --> E
    E --> F
    F --> G
    G --> H
    H --> I
    I --> J
    J --> K
    K --> L
    L --> M
    K --> N
    N --> O
    O --> P
    P --> Q
    Q --> R
    R --> L
    L --> S

    style A fill:#4A90E2
    style E fill:#FF6B6B
    style I fill:#4ECDC4
    style L fill:#95E1D3
    style O fill:#FFA500
    style P fill:#9B59B6
