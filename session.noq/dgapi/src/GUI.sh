#!/usr/bin/env bash
# ============================================================================
# GUI.sh — AItech / GoddessMatrix second-terminal display
# ============================================================================
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT_PATH="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"
DISPLAY_MODE=0
[[ "${1:-}" == "--display" ]] && DISPLAY_MODE=1

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

find_active_noq() {
    if [[ -n "${AITECH_NOQ_DIR:-}" ]]; then
        mkdir -p "$AITECH_NOQ_DIR"
        printf '%s\n' "$AITECH_NOQ_DIR"
        return 0
    fi
    local root_target="$(cd "$SCRIPT_DIR/../.." 2>/dev/null && pwd)"
    local newest="${root_target:-$SCRIPT_DIR/session.noq}"
    mkdir -p "$newest"
    printf '%s\n' "$newest"
}

NOQ_DIR="$(find_active_noq)"
export AITECH_NOQ_DIR="$NOQ_DIR"

launch_second_terminal() {
    local title="AItech GoddessMatrix GUI"
    local cmd
    printf -v cmd 'exec env AITECH_NOQ_DIR=%q bash %q --display' "$NOQ_DIR" "$SCRIPT_PATH"

    if [[ "${TARGET_OS:-}" == "unix" || "$OSTYPE" == darwin* ]] && command -v osascript >/dev/null 2>&1; then
        osascript -e "tell application \"Terminal\" to do script \"$cmd\"" >/dev/null 2>&1 &
    elif command -v gnome-terminal >/dev/null 2>&1; then
        gnome-terminal --title="$title" -- bash -lc "$cmd" >/dev/null 2>&1 &
    elif command -v mate-terminal >/dev/null 2>&1; then
        mate-terminal --title="$title" -- bash -lc "$cmd" >/dev/null 2>&1 &
    elif command -v xfce4-terminal >/dev/null 2>&1; then
        xfce4-terminal --title="$title" --command="bash -lc '$cmd'" >/dev/null 2>&1 &
    elif command -v konsole >/dev/null 2>&1; then
        konsole --new-tab -p tabtitle="$title" -e bash -lc "$cmd" >/dev/null 2>&1 &
    elif command -v kitty >/dev/null 2>&1; then
        kitty --title "$title" bash -lc "$cmd" >/dev/null 2>&1 &
    elif command -v alacritty >/dev/null 2>&1; then
        alacritty --title "$title" -e bash -lc "$cmd" >/dev/null 2>&1 &
    elif command -v xterm >/dev/null 2>&1; then
        xterm -T "$title" -e bash -lc "$cmd" >/dev/null 2>&1 &
    else
        bash "$SCRIPT_PATH" --display
        return $?
    fi

    local launcher_pid=$!
    disown "$launcher_pid" 2>/dev/null || true
    echo -e "${GREEN}[GUI] Display terminal launched.${NC}"
    return 0
}

if (( DISPLAY_MODE == 0 )); then
    launch_second_terminal
    exit $?
fi

if ! command -v tput >/dev/null 2>&1; then
    echo "GUI.sh requires 'tput'."
    exit 1
fi

ASCIIART="$NOQ_DIR/asciiart.txt"
TEXTART="$NOQ_DIR/textart.txt"
CHATART="$NOQ_DIR/chatart.txt"
PREFS_SH="$NOQ_DIR/prefs.sh"
PID_FILE="$NOQ_DIR/gui.pid"

mkdir -p "$NOQ_DIR"

if [[ -f "$PID_FILE" ]]; then
    old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ "$old_pid" =~ ^[0-9]+$ ]] && kill -0 "$old_pid" 2>/dev/null; then
        echo "An AItech GUI display is already running PID: $old_pid"; read -r; exit 0
    fi
fi
echo "$$" > "$PID_FILE"

[[ -f "$ASCIIART" ]] || cat > "$ASCIIART" <<'ARTEOF'
    ______   ____            __
   / AI  /  / __/___  _____/ /_
  /_____/  / /_/ __ `/ ___/ __/
 Goddess  / __/ /_/ / /  / /_
 Matrix  /_/  `____/_/   `__/
ARTEOF

[[ -f "$TEXTART" ]] || cat > "$TEXTART" <<'TEXTEOF'
[VIEW:commands] COMMANDS
Waiting for AItech engine data...
[/VIEW]
[VIEW:stats] STATS
Status: GUI connected
[/VIEW]
[PROGRESS:0] IDLE
TEXTEOF

[[ -f "$CHATART" ]] || printf '# chatart.txt — append-only chat log\n' > "$CHATART"

GUI_POLL_INTERVAL="${GUI_POLL_INTERVAL:-0.15}"
GUI_ART_ROWS="${GUI_ART_ROWS:-6}"
GUI_DEFAULT_VIEW="${GUI_DEFAULT_VIEW:-commands}"
GUI_SHOW_PATH="${GUI_SHOW_PATH:-1}"
[[ -f "$PREFS_SH" ]] && source "$PREFS_SH" 2>/dev/null || true

C_RESET=$'\033[0m'
C_BORDER=$'\033[38;5;57m'
C_ART=$'\033[38;5;183m'
C_HEADER=$'\033[38;5;220m'
C_TABLE=$'\033[38;5;250m'
C_AI=$'\033[38;5;141m'
C_USER=$'\033[38;5;87m'
C_SYS=$'\033[38;5;245m'
C_FILL=$'\033[38;5;57m'
C_EMPTY=$'\033[38;5;238m'

COLS=80; ROWS=24; ART_TOP=2; ART_ROWS=6; TABLE_TOP=9; TABLE_BOT=20; TABLE_HEIGHT=10
ROW_AI=21; ROW_PROGRESS=22; ROW_USER=23
MIDDLE_INDEX=0; MIDDLE_SCROLL=0; AI_SCROLL=0; USER_SCROLL=0; PROGRESS=0; PROGRESS_LABEL="IDLE"
CURRENT_AI=""; CURRENT_USER=""; CURRENT_SYS=""
VIEW_ORDER=(); VIEW_LINES=(); VIEW_TITLE=()

clamp_int() {
    local n="${1:-0}" min="${2:-0}" max="${3:-100}"
    [[ "$n" =~ ^-?[0-9]+$ ]] || n=0
    (( n < min )) && n=$min; (( n > max )) && n=$max; printf '%d' "$n"
}

repeat_char() {
    local char="$1" count="$2"
    (( count <= 0 )) && return
    printf '%*s' "$count" '' | tr ' ' "$char"
}

calculate_layout() {
    COLS=$(tput cols 2>/dev/null || echo 80); ROWS=$(tput lines 2>/dev/null || echo 24)
    (( COLS < 40 )) && COLS=40; (( ROWS < 12 )) && ROWS=12
    ART_TOP=2; ART_ROWS="$GUI_ART_ROWS"
    (( ART_ROWS < 3 )) && ART_ROWS=3
    local max_art=$(( ROWS / 3 ))
    (( max_art < 3 )) && max_art=3
    (( ART_ROWS > max_art )) && ART_ROWS=$max_art
    TABLE_TOP=$(( ART_TOP + ART_ROWS + 1 ))
    ROW_AI=$(( ROWS - 2 )); ROW_PROGRESS=$(( ROWS - 1 )); ROW_USER=$ROWS
    TABLE_BOT=$ROW_AI
    TABLE_HEIGHT=$(( TABLE_BOT - TABLE_TOP - 1 ))
    (( TABLE_HEIGHT < 1 )) && TABLE_HEIGHT=1
}

parse_textart() {
    VIEW_ORDER=(); VIEW_LINES=(); VIEW_TITLE=()
    local current_title="" accum="" line pv idx=-1

    while IFS= read -r line || [[ -n "$line" ]]; do
        if [[ "$line" == \[VIEW:*\]* ]]; then
            local vname="${line#\[VIEW:}"
            vname="${vname%%\]*}"
            current_title="${line#*]}"
            current_title="${current_title# }"
            accum=""
            VIEW_ORDER+=("$vname")
            idx=$((idx + 1))
        elif [[ "$line" == "[/VIEW]" ]]; then
            if (( idx >= 0 )); then
                VIEW_LINES[idx]="$accum"
                VIEW_TITLE[idx]="${current_title:-${VIEW_ORDER[idx]^^}}"
            fi
            current_title=""; accum=""
        elif [[ "$line" == \[PROGRESS:*\]* ]]; then
            pv="${line#\[PROGRESS:}"
            pv="${pv%%\]*}"
            PROGRESS=$(clamp_int "$pv" 0 100)
            PROGRESS_LABEL="${line#*]}"
            PROGRESS_LABEL="${PROGRESS_LABEL# }"
            [[ -z "$PROGRESS_LABEL" ]] && PROGRESS_LABEL="WORKING"
        elif (( idx >= 0 )); then
            if [[ -n "$accum" ]]; then accum+=$'\n'; fi
            accum+="$line"
        fi
    done < "$TEXTART"

    if (( MIDDLE_INDEX >= ${#VIEW_ORDER[@]} )); then MIDDLE_INDEX=0; MIDDLE_SCROLL=0; fi
}

parse_chatart() {
    CURRENT_AI=""; CURRENT_USER=""; CURRENT_SYS=""
    local line
    while IFS= read -r line || [[ -n "$line" ]]; do
        case "$line" in
            "[AI]"*)  CURRENT_AI="${line:5}" ;;
            "[YOU]"*) CURRENT_USER="${line:6}" ;;
            "[SYS]"*) CURRENT_SYS="${line:6}" ;;
        esac
    done < "$CHATART"
}

next_view() {
    local direction="${1:-1}" count=${#VIEW_ORDER[@]}
    (( count == 0 )) && return
    MIDDLE_INDEX=$(( (MIDDLE_INDEX + direction + count) % count ))
    MIDDLE_SCROLL=0
}

draw_header() {
    local title=" AItech / GoddessMatrix " path_label=""
    (( GUI_SHOW_PATH == 1 )) && path_label=" $NOQ_DIR "
    tput cup 0 0; tput el; printf '%s' "$C_BORDER"; repeat_char '═' "$COLS"; printf '%s' "$C_RESET"
    tput cup 0 2; printf '%s%s%s' "$C_HEADER" "$title" "$C_RESET"
    if [[ -n "$path_label" && ${#path_label} -lt $(( COLS - ${#title} - 5 )) ]]; then
        tput cup 0 $(( COLS - ${#path_label} - 1 ))
        printf '%s%s%s' "$C_SYS" "$path_label" "$C_RESET"
    fi
}

draw_art_panel() {
    local width=$(( COLS - 4 )) row=0 line
    (( width < 1 )) && width=1
    while (( row < ART_ROWS )); do
        tput cup $(( ART_TOP - 1 + row )) 0; tput el
        line=""
        IFS= read -r line < <(sed -n "$((row + 1))p" "$ASCIIART" 2>/dev/null)
        printf '%s│%s %s%-*.*s%s %s│%s' "$C_BORDER" "$C_RESET" "$C_ART" "$width" "$width" "$line" "$C_RESET" "$C_BORDER" "$C_RESET"
        row=$(( row + 1 ))
    done
}

draw_table() {
    local title="COMMANDS" content=""
    if (( ${#VIEW_ORDER[@]} > 0 )); then
        title="${VIEW_TITLE[$MIDDLE_INDEX]:-${VIEW_ORDER[$MIDDLE_INDEX]^^}}"
        content="${VIEW_LINES[$MIDDLE_INDEX]:-}"
    fi
    local width=$(( COLS - 4 ))
    (( width < 1 )) && width=1
    local -a lines=()
    local line
    while IFS= read -r line || [[ -n "$line" ]]; do lines+=("$line"); done <<< "$content"

    local total=${#lines[@]}
    local max_scroll=$(( total > TABLE_HEIGHT ? total - TABLE_HEIGHT : 0 ))
    (( MIDDLE_SCROLL > max_scroll )) && MIDDLE_SCROLL=$max_scroll
    (( MIDDLE_SCROLL < 0 )) && MIDDLE_SCROLL=0

    tput cup $(( TABLE_TOP - 2 )) 0; tput el
    local hint="←/→ view  ↑/↓ scroll  PgUp/PgDn  Home latest  q close"
    printf '%s[%s]%s %s%s%s' "$C_HEADER" "$title" "$C_RESET" "$C_SYS" "${hint:0:$((COLS-${#title}-5))}" "$C_RESET"

    local row idx=$MIDDLE_SCROLL
    for ((row=0; row<TABLE_HEIGHT; row++)); do
        tput cup $(( TABLE_TOP - 1 + row )) 0; tput el
        if (( idx < total )); then
            printf '%s│%s %s%-*.*s%s %s│%s' "$C_BORDER" "$C_RESET" "$C_TABLE" "$width" "$width" "${lines[idx]}" "$C_RESET" "$C_BORDER" "$C_RESET"
        else
            printf '%s│%s %-*s %s│%s' "$C_BORDER" "$C_RESET" "$width" '' "$C_BORDER" "$C_RESET"
        fi
        idx=$(( idx + 1 ))
    done
}

draw_chat_bars() {
    local avail=$(( COLS - 8 ))
    (( avail < 1 )) && avail=1
    local ai_max=$(( ${#CURRENT_AI} > avail ? ${#CURRENT_AI} - avail : 0 ))
    local you_max=$(( ${#CURRENT_USER} > avail ? ${#CURRENT_USER} - avail : 0 ))
    (( AI_SCROLL > ai_max )) && AI_SCROLL=$ai_max
    (( USER_SCROLL > you_max )) && USER_SCROLL=$you_max
    (( AI_SCROLL < 0 )) && AI_SCROLL=0
    (( USER_SCROLL < 0 )) && USER_SCROLL=0

    tput cup $(( ROW_AI - 1 )) 0; tput el
    printf '%sAI ▶ %-*.*s%s' "$C_AI" "$avail" "$avail" "${CURRENT_AI:$AI_SCROLL:$avail}" "$C_RESET"

    local bar_width=$(( COLS - 2 ))
    local fill=$(( PROGRESS * bar_width / 100 ))
    local empty=$(( bar_width - fill ))
    tput cup $(( ROW_PROGRESS - 1 )) 0; tput el
    printf '%s' "$C_FILL"; repeat_char '█' "$fill"
    printf '%s' "$C_EMPTY"; repeat_char '░' "$empty"
    printf '%s' "$C_RESET"
    local label="${PROGRESS}% ${PROGRESS_LABEL}"
    [[ -n "$CURRENT_SYS" ]] && label+=" | ${CURRENT_SYS}"
    label="${label:0:$bar_width}"
    tput cup $(( ROW_PROGRESS - 1 )) $(( (COLS - ${#label}) / 2 ))
    printf '%s%s%s' "$C_SYS" "$label" "$C_RESET"

    tput cup $(( ROW_USER - 1 )) 0; tput el
    printf '%sYOU▶ %-*.*s%s' "$C_USER" "$avail" "$avail" "${CURRENT_USER:$USER_SCROLL:$avail}" "$C_RESET"
}

draw_full() {
    tput clear; draw_header; draw_art_panel; draw_table; draw_chat_bars
}

LAST_ART_MTIME=0; LAST_TEXT_MTIME=0; LAST_CHAT_MTIME=0

mtime() {
    stat -c '%Y:%s' "$1" 2>/dev/null || stat -f '%m:%z' "$1" 2>/dev/null || echo '0:0'
}

refresh_changed() {
    local a t c changed=0
    a=$(mtime "$ASCIIART"); t=$(mtime "$TEXTART"); c=$(mtime "$CHATART")
    if [[ "$a" != "$LAST_ART_MTIME" ]]; then LAST_ART_MTIME="$a"; changed=1; fi
    if [[ "$t" != "$LAST_TEXT_MTIME" ]]; then LAST_TEXT_MTIME="$t"; parse_textart; changed=1; fi
    if [[ "$c" != "$LAST_CHAT_MTIME" ]]; then LAST_CHAT_MTIME="$c"; parse_chatart; changed=1; fi
    (( changed )) && draw_full
}

enable_mouse() { printf '\033[?1000h\033[?1006h'; }
disable_mouse() { printf '\033[?1000l\033[?1006l'; }

handle_sgr_mouse() {
    local sequence="$1"
    local body="${sequence%[Mm]}"
    local btn="${body%%;*}"
    case "$btn" in
        64) MIDDLE_SCROLL=$(( MIDDLE_SCROLL > 0 ? MIDDLE_SCROLL - 1 : 0 )); draw_table ;;
        65) MIDDLE_SCROLL=$(( MIDDLE_SCROLL + 1 )); draw_table ;;
        0)  MIDDLE_SCROLL=0; AI_SCROLL=0; USER_SCROLL=0; draw_full ;;
    esac
}

cleanup() {
    disable_mouse 2>/dev/null || true
    tput cnorm 2>/dev/null || true
    tput rmcup 2>/dev/null || true
    [[ -f "$PID_FILE" ]] && [[ "$(cat "$PID_FILE" 2>/dev/null || true)" == "$$" ]] && rm -f "$PID_FILE"
}

on_resize() { calculate_layout; parse_textart; parse_chatart; draw_full; }
trap cleanup EXIT INT TERM
trap on_resize WINCH

main_display_loop() {
    calculate_layout; parse_textart; parse_chatart
    tput smcup; tput civis; enable_mouse; draw_full

    LAST_ART_MTIME=$(mtime "$ASCIIART"); LAST_TEXT_MTIME=$(mtime "$TEXTART"); LAST_CHAT_MTIME=$(mtime "$CHATART")
    local key k2 k3 seq mc
    while true; do
        key=""
        IFS= read -rsn1 -t "$GUI_POLL_INTERVAL" key 2>/dev/null || true
        if [[ -n "$key" ]]; then
            case "$key" in
                q|Q) break ;;
                $'\x1b')
                    k2=""; k3=""
                    IFS= read -rsn1 -t 0.05 k2 2>/dev/null || true
                    if [[ "$k2" == '[' ]]; then
                        IFS= read -rsn1 -t 0.05 k3 2>/dev/null || true
                        case "$k3" in
                            A) MIDDLE_SCROLL=$(( MIDDLE_SCROLL > 0 ? MIDDLE_SCROLL - 1 : 0 )); draw_table ;;
                            B) MIDDLE_SCROLL=$(( MIDDLE_SCROLL + 1 )); draw_table ;;
                            C) next_view 1; draw_table ;;
                            D) next_view -1; draw_table ;;
                            H) MIDDLE_SCROLL=0; AI_SCROLL=0; USER_SCROLL=0; draw_full ;;
                            5) IFS= read -rsn1 -t 0.05 mc 2>/dev/null || true; MIDDLE_SCROLL=$(( MIDDLE_SCROLL > TABLE_HEIGHT ? MIDDLE_SCROLL - TABLE_HEIGHT : 0 )); draw_table ;;
                            6) IFS= read -rsn1 -t 0.05 mc 2>/dev/null || true; MIDDLE_SCROLL=$(( MIDDLE_SCROLL + TABLE_HEIGHT )); draw_table ;;
                            '<')
                                seq=""
                                while IFS= read -rsn1 -t 0.05 mc 2>/dev/null; do
                                    seq+="$mc"
                                    [[ "$mc" == M || "$mc" == m ]] && break
                                done
                                handle_sgr_mouse "$seq"
                                ;;
                        esac
                    fi
                    ;;
                h) AI_SCROLL=$(( AI_SCROLL > 0 ? AI_SCROLL - 1 : 0 )); draw_chat_bars ;;
                l) AI_SCROLL=$(( AI_SCROLL + 1 )); draw_chat_bars ;;
                r|R) parse_textart; parse_chatart; draw_full ;;
            esac
        fi
        refresh_changed
    done
}

main_display_loop
exit 0
