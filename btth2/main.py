from datetime import date
from enum import Enum
import re
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

app = FastAPI(
    title="IT Asset Management API",
    version="1.0.0",
    description="Hệ thống API quản lý danh mục tài sản thiết bị CNTT và cấp phát nhân sự",
)

# --- 1. ENUMS & MODELS (Quy tắc xử lý & Validation) ---


class AssetStatus(str, Enum):
    READY = "READY"
    ALLOCATED = "ALLOCATED"
    REPAIRING = "REPAIRING"
    SCRAPPED = "SCRAPPED"


# Regex Pattern chuẩn để kiểm tra định dạng email
EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"


# Model cho Tài sản thiết bị
class AssetCreate(BaseModel):
    serial_number: str = Field(..., description="Mã thiết bị (Duy nhất)")
    model: str = Field(
        ..., min_length=2, max_length=255, description="Tên/Model thiết bị"
    )
    stock_available: int = Field(
        ..., ge=0, description="Số lượng tồn kho khả dụng (>= 0)"
    )
    status: AssetStatus = Field(
        default=AssetStatus.READY, description="Trạng thái tài sản"
    )

    @field_validator("serial_number", "model")
    @classmethod
    def strip_spaces(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Không được phép để trống hoặc chỉ chứa dấu cách")
        return v.strip()


class AssetResponse(AssetCreate):
    id: int


# Model cho Nghiệp vụ cấp phát
class AllocationCreate(BaseModel):
    asset_id: int = Field(..., description="ID của tài sản thiết bị")
    employee_email: str = Field(..., description="Email nhân sự tiếp nhận")
    allocated_quantity: int = Field(
        ..., gt=0, description="Số lượng cấp phát phải lớn hơn 0"
    )
    start_date: date = Field(..., description="Ngày bàn giao (YYYY-MM-DD)")
    duration_months: int = Field(
        ..., ge=1, le=12, description="Thời gian mượn từ 1 đến 12 tháng"
    )

    @field_validator("employee_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        email = v.strip()
        if not re.match(EMAIL_REGEX, email):
            raise ValueError("Định dạng email của nhân viên không hợp lệ")
        return email


class AllocationResponse(AllocationCreate):
    id: int


# --- 2. DATA STORAGE (Dữ liệu mẫu) ---

assets_db: List[dict] = [
    {
        "id": 1,
        "serial_number": "SN-MAC-01",
        "model": "MacBook Pro M3",
        "stock_available": 5,
        "status": AssetStatus.READY,
    },
    {
        "id": 2,
        "serial_number": "SN-DELL-02",
        "model": "Dell UltraSharp 27",
        "stock_available": 10,
        "status": AssetStatus.READY,
    },
    {
        "id": 3,
        "serial_number": "SN-THINK-03",
        "model": "ThinkPad X1 Carbon",
        "stock_available": 0,
        "status": AssetStatus.REPAIRING,
    },
]

allocations_db: List[dict] = [
    {
        "id": 1,
        "asset_id": 1,
        "employee_email": "dev.nguyen@company.com",
        "allocated_quantity": 1,
        "start_date": date(2026, 7, 1),
        "duration_months": 12,
    }
]

asset_id_counter = 3
allocation_id_counter = 1


# --- 3. ASSET ENDPOINTS ---


@app.post(
    "/assets",
    response_model=AssetResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Assets"],
)
def create_asset(asset_data: AssetCreate):
    global asset_id_counter

    # Kiểm tra trùng serial_number (Unique)
    for asset in assets_db:
        if (
            asset["serial_number"].strip().upper()
            == asset_data.serial_number.strip().upper()
        ):
            raise HTTPException(
                status_code=400,
                detail=f"Mã Serial Number '{asset_data.serial_number}' đã tồn tại trong hệ thống.",
            )

    asset_id_counter += 1
    new_asset = asset_data.model_dump()
    new_asset["id"] = asset_id_counter
    assets_db.append(new_asset)
    return new_asset


@app.get("/assets", response_model=List[AssetResponse], tags=["Assets"])
def get_assets(
    keyword: Optional[str] = Query(
        None, description="Tìm kiếm không phân biệt hoa thường theo serial_number hoặc model"
    ),
    status: Optional[AssetStatus] = Query(
        None, description="Lọc theo trạng thái hiện tại"
    ),
    min_stock: Optional[int] = Query(
        None, description="Lọc số lượng tồn kho khả dụng tối thiểu"
    ),
):
    results = assets_db

    # Tìm kiếm theo keyword
    if keyword:
        kw = keyword.lower()
        results = [
            a
            for a in results
            if (kw in a["serial_number"].lower() or kw in a["model"].lower())
        ]

    # Lọc theo trạng thái status
    if status:
        results = [a for a in results if a["status"] == status]

    # Lọc theo tồn kho tối thiểu min_stock
    if min_stock is not None:
        results = [a for a in results if a["stock_available"] >= min_stock]

    return results


@app.get("/assets/{asset_id}", response_model=AssetResponse, tags=["Assets"])
def get_asset_by_id(asset_id: int):
    for asset in assets_db:
        if asset["id"] == asset_id:
            return asset
    raise HTTPException(status_code=404, detail="Asset not found")


@app.put("/assets/{asset_id}", response_model=AssetResponse, tags=["Assets"])
def update_asset(asset_id: int, asset_data: AssetCreate):
    for asset in assets_db:
        if asset["id"] == asset_id:
            # Kiểm tra trùng serial_number với các tài sản khác
            for other_asset in assets_db:
                if (
                    other_asset["id"] != asset_id
                    and other_asset["serial_number"].strip().upper()
                    == asset_data.serial_number.strip().upper()
                ):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Mã Serial Number '{asset_data.serial_number}' đã được sử dụng bởi thiết bị khác.",
                    )

            asset.update(asset_data.model_dump())
            return asset

    raise HTTPException(status_code=404, detail="Asset not found")


@app.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Assets"])
def delete_asset(asset_id: int):
    global assets_db
    for i, asset in enumerate(assets_db):
        if asset["id"] == asset_id:
            del assets_db[i]
            return
    raise HTTPException(status_code=404, detail="Asset not found")


# --- 4. ALLOCATION ENDPOINTS ---


@app.post(
    "/allocations",
    response_model=AllocationResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Allocations"],
)
def create_allocation(allocation_data: AllocationCreate):
    global allocation_id_counter

    # 1. Kiểm tra asset_id có tồn tại không
    selected_asset = None
    for asset in assets_db:
        if asset["id"] == allocation_data.asset_id:
            selected_asset = asset
            break

    if not selected_asset:
        raise HTTPException(
            status_code=400,
            detail=f"Asset ID {allocation_data.asset_id} không tồn tại trên hệ thống.",
        )

    # 2. Kiểm tra trạng thái thiết bị phải là READY
    if selected_asset["status"] != AssetStatus.READY:
        raise HTTPException(
            status_code=400,
            detail=f"Không thể bàn giao! Thiết bị đang ở trạng thái {selected_asset['status']}. Chỉ thiết bị READY mới được phép cấp phát.",
        )

    # 3. Kiểm tra số lượng tồn kho khả dụng
    if allocation_data.allocated_quantity > selected_asset["stock_available"]:
        raise HTTPException(
            status_code=400,
            detail=f"Không đủ hàng tồn kho! Số lượng yêu cầu ({allocation_data.allocated_quantity}) vượt quá số lượng khả dụng hiện tại ({selected_asset['stock_available']}).",
        )

    # Nghiệp vụ: Khấu trừ số lượng tồn kho của thiết bị sau khi cấp phát thành công
    selected_asset["stock_available"] -= allocation_data.allocated_quantity

    # Nếu số lượng tồn kho sau khi trừ bằng 0, tự động cập nhật trạng thái sang ALLOCATED
    if selected_asset["stock_available"] == 0:
        selected_asset["status"] = AssetStatus.ALLOCATED

    # Lưu thông tin cấp phát
    allocation_id_counter += 1
    new_allocation = allocation_data.model_dump()
    new_allocation["id"] = allocation_id_counter
    allocations_db.append(new_allocation)

    return new_allocation


@app.get("/allocations", response_model=List[AllocationResponse], tags=["Allocations"])
def get_allocations():
    return allocations_db