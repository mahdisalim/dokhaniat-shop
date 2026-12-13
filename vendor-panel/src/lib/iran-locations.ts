import iranLocations from '@/data/iran-locations.json';

export const IR_PROVINCES = iranLocations.provinces.map((province) => province.name);
export const IR_CITIES = [...new Set(iranLocations.cities.map((city) => city.name))]
  .sort((left, right) => left.localeCompare(right, 'fa'));

export function iranCitiesForProvince(provinceName: string): string[] {
  const province = iranLocations.provinces.find((item) => item.name === provinceName);
  if (!province) return IR_CITIES;
  return [...new Set(iranLocations.cities.filter((city) => city.provinceId === province.id).map((city) => city.name))]
    .sort((left, right) => left.localeCompare(right, 'fa'));
}
