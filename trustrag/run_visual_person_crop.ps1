param(
    [string]$PythonPath = '.\.venv\Scripts\python.exe',
    [string]$Manifest = 'data\visual\manifest.jsonl',
    [string]$BoxAnnotations = 'data\visual\open-images\metadata\validation-annotations-bbox.csv',
    [string]$QdrantPath = 'store\visual-qdrant',
    [string]$PersonCollection = 'visual_persons_openimages100_instances_v2',
    [int]$Port = 8020
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $PythonPath)) {
    throw "Không thấy Python environment tại $PythonPath. Hãy chạy script từ thư mục trustrag."
}
if (-not (Test-Path -LiteralPath $Manifest)) {
    throw "Không thấy corpus manifest: $Manifest"
}
if (-not (Test-Path -LiteralPath $BoxAnnotations)) {
    throw "Không thấy Open Images bbox CSV: $BoxAnnotations"
}

# Embedded Qdrant chỉ cho một process mở database tại một thời điểm.
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    throw "Port $Port đang có server chạy. Nhấn Ctrl+C ở terminal server trước, rồi chạy lại script."
}

Write-Host 'Đang tạo vector cho từng person crop; bỏ bbox nhóm và ảnh minh họa. Collection ảnh toàn khung được giữ nguyên.'
& $PythonPath -X utf8 -m trustrag.visual_cli index-person-crops `
    --manifest $Manifest `
    --box-annotations $BoxAnnotations `
    --qdrant-path $QdrantPath `
    --collection $PersonCollection
if ($LASTEXITCODE -ne 0) {
    throw "Index person crop thất bại (exit code $LASTEXITCODE)."
}

# Cho API biết collection crop mới; collection toàn ảnh vẫn giữ tên mặc định.
$env:TRUSTRAG_QDRANT_PATH = $QdrantPath
$env:TRUSTRAG_VISUAL_COLLECTION = 'visual_images_v1'
$env:TRUSTRAG_VISUAL_PERSON_COLLECTION = $PersonCollection

Write-Host "Mở http://127.0.0.1:$Port/ rồi chọn 'Từng người (thử nghiệm)' để so sánh."
& $PythonPath -X utf8 -m uvicorn trustrag.visual_api:app `
    --host 127.0.0.1 --port $Port --workers 1
if ($LASTEXITCODE -ne 0) {
    throw "Không khởi động được Visual Retrieval API (exit code $LASTEXITCODE)."
}
