#!/usr/bin/env python3.12
"""
##########################################################################################
# Liscense for Specific Graduated source files: Apachev2.0... enables wider use cases    #
#   Copyright <2026> <DGApproved>                                                        #
#                                                                                        #
#   Licensed under the Apache License, Version 2.0 (the "License");                      #
#   you may not use this file except in compliance with the License.                     #
#   You may obtain a copy of the License at                                              #
#                                                                                        #
#       http://www.apache.org/licenses/LICENSE-2.0                                       #
#                                                                                        #
#   Unless required by applicable law or agreed to in writing, software                  #
#   distributed under the License is distributed on an "AS IS" BASIS,                    #
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.             #
#   See the License for the specific language governing permissions and                  #
#   limitations under the License.                                                       #
##########################################################################################
"""

#!/usr/bin/env python3.12
import os, json, argparse
from gguf import GGUFReader

def expand(gguf_path, out_dir):
    print(f"[*] Splicing {gguf_path} into {out_dir}/")
    os.makedirs(out_dir, exist_ok=True)
    tensors_dir = os.path.join(out_dir, "tensors")
    os.makedirs(tensors_dir, exist_ok=True)

    reader = GGUFReader(gguf_path)
    metadata = {}
    
    print("\n--- GGUF METADATA ---")
    for field in reader.fields.values():
        val = field.parts[-1].tolist() if hasattr(field.parts[-1], 'tolist') else field.parts[-1]
        if isinstance(val, list) and len(val) > 0 and isinstance(val[0], bytes):
            val = [v.decode('utf-8', 'ignore') for v in val]
        elif isinstance(val, bytes):
            val = val.decode('utf-8', 'ignore')
        metadata[field.name] = val
        
        # Print key metadata for user inspection
        if field.name.startswith("general.") or field.name.startswith("aitech."):
            print(f"  {field.name}: {val}")
    print("---------------------\n")

    with open(os.path.join(out_dir, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=4)

    # --- PROVENANCE & RIGHTS PROTECTION GATE ---
    license_info = str(metadata.get("general.license", "")).lower()
    description = str(metadata.get("general.description", "")).lower()
    extraction_flag = str(metadata.get("aitech.extraction_permitted", "true")).lower()
    
    is_protected = (extraction_flag == "false" or "proprietary" in license_info or "no-derivatives" in license_info or "do not extract" in description)

    if is_protected:
        print("\033[1;33m[!] RESTRICTED SOURCE DETECTED\033[0m")
        print("    The author of this GGUF has marked it for as-is inference only.")
        if extraction_flag == "false":
            print("    Flag: aitech.extraction_permitted = false")
        if "proprietary" in license_info or "no-derivatives" in license_info:
            print(f"    License: {metadata.get('general.license')}")
        
        print("\n    HONOR SYSTEM: This tool allows you to inspect the weights for research")
        print("    and analysis. Please respect the original developers' boundaries and")
        print("    avoid unauthorized fragmentation or redistribution of their source.")
        print("    the idea is similar to Apple's fameous please dont steal poem about")
        print("    redistribution, where personal use analysis/modification isn't theft")
        
        try:
            ans = input("\n    Override author preference and extract tensors anyway? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "n"
        
        if ans not in ("y", "yes"):
            print("    Extraction cancelled. Metadata saved to metadata.json for inspection.")
            return
    else:
        try:
            ans = input("Proceed with tensor extraction? [Y/n]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "y"
        
        if ans in ("n", "no"):
            print("    Extraction cancelled. Metadata saved to metadata.json for inspection.")
            return
    # -----------------------------------------

    tensor_infos = []
    with open(gguf_path, "rb") as f:
        for i, t in enumerate(reader.tensors):
            tensor_infos.append({
                "index": i, "name": t.name, "shape": list(t.shape), 
                "type": t.tensor_type.name, "offset": t.data_offset
            })
            # CORRECTED: Data offset is relative to the end of the header
            f.seek(reader.data_offset + t.data_offset)
            data = f.read(t.n_bytes)
            safe_name = t.name.replace("/", "_")
            with open(os.path.join(tensors_dir, f"{i:04d}_{safe_name}.bin"), "wb") as tf:
                tf.write(data)

    with open(os.path.join(out_dir, "tensor_info.json"), "w", encoding="utf-8") as f:
        json.dump(tensor_infos, f, indent=4)
    print(f"[✓] Extracted metadata and {len(tensor_infos)} tensor blobs.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    args = parser.parse_args()
    expand(args.file, f"{os.path.splitext(args.file)[0]}.gguf")
