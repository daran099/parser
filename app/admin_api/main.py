import secrets
from typing import Annotated

from fastapi import FastAPI, Depends, HTTPException, Query, Security, status
from fastapi.security import APIKeyHeader

from app.common.schemas import ItemCreate, ItemList, ItemOut, ItemUpdate, ItemId
from app.common import queries
from app.common.config import ADMIN_API_KEY
from app.common.models import Item

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(key: str | None = Security(api_key_header)) -> None:
    if not ADMIN_API_KEY or key is None or not secrets.compare_digest(
        key.encode(), ADMIN_API_KEY.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing API key")


app = FastAPI(title="Admin API", dependencies=[Depends(require_api_key)])


@app.post("/items", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
async def create_item(payload: ItemCreate) -> Item:
    try:
        return await queries.add_item(payload.name, payload.url)
    except queries.ItemAlreadyExistsError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Товар с такой ссылкой уже есть")


@app.get("/items", response_model=ItemList)
async def list_items(
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ItemList:
    items, total = await queries.get_items(offset, limit)
    return ItemList(
        total=total,
        offset=offset,
        limit=limit,
        items=[ItemOut.model_validate(i) for i in items],
    )


@app.get("/items/{item_id}", response_model=ItemOut)
async def read_item(item_id: ItemId) -> Item:
    item = await queries.get_item(item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Товар не найден")
    return item


@app.patch("/items/{item_id}", response_model=ItemOut)
async def patch_item(item_id: ItemId, payload: ItemUpdate) -> Item:
    try:
        item = await queries.update_item(item_id, payload.model_dump(exclude_unset=True))
    except queries.ItemAlreadyExistsError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Товар с такой ссылкой уже есть")
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Товар не найден")
    return item


@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_item(item_id: ItemId) -> None:
    if not await queries.delete_item(item_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Товар не найден")