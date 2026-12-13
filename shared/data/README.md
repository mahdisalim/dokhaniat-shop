# Iran province and city suggestions

`iran-locations.json` is the canonical offline lookup used by the customer address form and vendor panels. It contains 31 provinces and 1,354 city labels. Matching snapshots live inside `frontend/src/data/` and `vendor-panel/src/data/` because Docker builds each panel from its own directory as the build context. The frontend node test verifies that both panel copies exactly match this source.

The snapshot was prepared on 2026-12-13 from [`mekramy/ircity`](https://github.com/mekramy/ircity):

- `province.json`, blob `6d4e7a54e0159fd397ed7ab3912ae4b01f51f303`
- `city.json`, blob `360312e79ab71404cf6828c67a85bf1f16d7bcf5`

The snapshot keeps upstream city rows with `type: 0`; numbered subdivision rows are omitted from suggestions. The picker is only a convenience: existing values remain intact and free text is still accepted by the current forms.

The upstream ISC notice is included in [`IRAN-LOCATIONS-LICENSE.txt`](./IRAN-LOCATIONS-LICENSE.txt).
