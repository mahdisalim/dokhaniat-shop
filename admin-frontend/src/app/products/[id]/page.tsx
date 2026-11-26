"use client";
import { useParams } from "next/navigation";
import ProductForm from "@/components/admin/ProductForm";

export default function EditProductPage() {
  const params = useParams();
  const id = Number(params.id);
  if (!id) return <p className="muted">محصول نامعتبر است</p>;
  return <ProductForm mode="edit" productId={id} />;
}
