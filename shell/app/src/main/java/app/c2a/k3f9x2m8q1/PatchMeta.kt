package app.c2a.k3f9x2m8q1

import android.content.Context
import java.io.ByteArrayOutputStream

/** Reads the per-build asset configuration and falls back safely on every failure. */
object PatchMeta {
    private const val CONFIG_ASSET = "c2a_config.json"
    private const val MAX_CONFIG_BYTES = 4096

    internal data class Config(
        val themeColor: Int = DEFAULT_THEME_COLOR,
        val immersive: Boolean = false,
        val darkAllowed: Boolean = true,
        val zoomLocked: Boolean = false,
        val keepScreenOn: Boolean = false,
        val mediaAutoplay: Boolean = false,
        val virtualDpad: Boolean = false
    )

    private val DEFAULT_CONFIG = Config()

    internal fun parse(contents: String?): Config {
        if (contents == null || contents.toByteArray(Charsets.UTF_8).size > MAX_CONFIG_BYTES) {
            return DEFAULT_CONFIG
        }
        val root = runCatching { JsonConfigReader(contents).parseObjectDocument() }
            .getOrElse { return DEFAULT_CONFIG }
        val theme = root["theme"] as? Map<*, *>
        val color = parseHexColor(theme?.get("color") as? String) ?: DEFAULT_THEME_COLOR
        val safe = root["safe"] as? String ?: "pad"
        val dark = root["dark"] as? String ?: "auto"
        val zoom = root["zoom"] as? String ?: "free"
        val keepScreenOn = root["keepScreenOn"] as? Boolean ?: false
        val mediaAutoplay = root["mediaAutoplay"] as? Boolean ?: false
        val virtualDpad = if (root["schema"] == 2.0) {
            root["virtualDpad"] as? Boolean ?: false
        } else {
            false
        }
        return Config(
            themeColor = color,
            immersive = safe == "immersive",
            darkAllowed = dark != "off",
            zoomLocked = zoom == "lock",
            keepScreenOn = keepScreenOn,
            mediaAutoplay = mediaAutoplay,
            virtualDpad = virtualDpad
        )
    }

    fun themeColor(ctx: Context): Int = config(ctx).themeColor

    fun immersive(ctx: Context): Boolean = config(ctx).immersive

    fun darkAllowed(ctx: Context): Boolean = config(ctx).darkAllowed

    fun zoomLocked(ctx: Context): Boolean = config(ctx).zoomLocked

    fun keepScreenOn(ctx: Context): Boolean = config(ctx).keepScreenOn

    fun mediaAutoplay(ctx: Context): Boolean = config(ctx).mediaAutoplay

    fun virtualDpad(ctx: Context): Boolean = config(ctx).virtualDpad

    private fun config(ctx: Context): Config = runCatching {
        val bytes = ctx.assets.open(CONFIG_ASSET).use { input ->
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(1024)
            while (output.size() <= MAX_CONFIG_BYTES) {
                val remaining = MAX_CONFIG_BYTES + 1 - output.size()
                val count = input.read(buffer, 0, minOf(buffer.size, remaining))
                if (count < 0) break
                output.write(buffer, 0, count)
            }
            output.toByteArray()
        }
        if (bytes.size > MAX_CONFIG_BYTES) DEFAULT_CONFIG else parse(String(bytes, Charsets.UTF_8))
    }.getOrElse { DEFAULT_CONFIG }

    private fun parseHexColor(value: String?): Int? {
        if (value == null || !value.startsWith('#')) return null
        val hex = value.substring(1)
        if ((hex.length != 6 && hex.length != 8) || hex.any { it.digitToIntOrNull(16) == null }) {
            return null
        }
        return runCatching {
            val parsed = hex.toLong(16).toInt()
            if (hex.length == 6) parsed or 0xFF000000.toInt() else parsed
        }.getOrNull()
    }

    private const val DEFAULT_THEME_COLOR: Int = -1 // #FFFFFFFF

    /** Strict, bounded JSON reader for the small generated runtime config. */
    private class JsonConfigReader(private val source: String) {
        private var position = 0

        fun parseObjectDocument(): Map<*, *> {
            val value = parseValue(0) as? Map<*, *> ?: error("JSON root must be an object")
            skipWhitespace()
            require(position == source.length) { "Trailing content after JSON value" }
            return value
        }

        private fun parseValue(depth: Int): Any? {
            require(depth <= 64) { "JSON nesting limit exceeded" }
            skipWhitespace()
            require(position < source.length) { "Unexpected end of JSON" }
            return when (source[position]) {
                '{' -> parseObject(depth + 1)
                '[' -> parseArray(depth + 1)
                '"' -> parseString()
                't' -> parseLiteral("true", true)
                'f' -> parseLiteral("false", false)
                'n' -> parseLiteral("null", null)
                '-', in '0'..'9' -> parseNumber()
                else -> error("Unexpected JSON token")
            }
        }

        private fun parseObject(depth: Int): Map<String, Any?> {
            expect('{')
            skipWhitespace()
            val result = linkedMapOf<String, Any?>()
            if (consume('}')) return result
            while (true) {
                skipWhitespace()
                require(position < source.length && source[position] == '"') { "Object key must be a string" }
                val key = parseString()
                skipWhitespace()
                expect(':')
                val value = parseValue(depth)
                require(!result.containsKey(key)) { "Duplicate object key" }
                result[key] = value
                skipWhitespace()
                if (consume('}')) return result
                expect(',')
            }
        }

        private fun parseArray(depth: Int): List<Any?> {
            expect('[')
            skipWhitespace()
            val result = mutableListOf<Any?>()
            if (consume(']')) return result
            while (true) {
                result += parseValue(depth)
                skipWhitespace()
                if (consume(']')) return result
                expect(',')
            }
        }

        private fun parseString(): String {
            expect('"')
            val result = StringBuilder()
            while (position < source.length) {
                val character = source[position++]
                when (character) {
                    '"' -> return result.toString()
                    '\\' -> {
                        require(position < source.length) { "Incomplete JSON escape" }
                        when (val escaped = source[position++]) {
                            '"', '\\', '/' -> result.append(escaped)
                            'b' -> result.append('\b')
                            'f' -> result.append('\u000C')
                            'n' -> result.append('\n')
                            'r' -> result.append('\r')
                            't' -> result.append('\t')
                            'u' -> {
                                require(position + 4 <= source.length) { "Incomplete Unicode escape" }
                                val codeUnit = source.substring(position, position + 4).toIntOrNull(16)
                                    ?: error("Invalid Unicode escape")
                                result.append(codeUnit.toChar())
                                position += 4
                            }
                            else -> error("Invalid JSON escape")
                        }
                    }
                    else -> {
                        require(character >= ' ') { "Unescaped control character in JSON string" }
                        result.append(character)
                    }
                }
            }
            error("Unterminated JSON string")
        }

        private fun parseNumber(): Double {
            val start = position
            consume('-')
            if (consume('0')) {
                require(position >= source.length || source[position] !in '0'..'9') { "Leading zero in JSON number" }
            } else {
                require(consumeDigits()) { "Invalid JSON number" }
            }
            if (consume('.')) require(consumeDigits()) { "Invalid JSON fraction" }
            if (position < source.length && source[position] in "eE") {
                position++
                if (position < source.length && source[position] in "+-") position++
                require(consumeDigits()) { "Invalid JSON exponent" }
            }
            return source.substring(start, position).toDoubleOrNull() ?: error("Invalid JSON number")
        }

        private fun parseLiteral(token: String, value: Any?): Any? {
            require(source.startsWith(token, position)) { "Invalid JSON literal" }
            position += token.length
            return value
        }

        private fun consumeDigits(): Boolean {
            val start = position
            while (position < source.length && source[position] in '0'..'9') position++
            return position > start
        }

        private fun skipWhitespace() {
            while (position < source.length && source[position] in " \t\r\n") position++
        }

        private fun expect(character: Char) {
            require(consume(character)) { "Expected '$character'" }
        }

        private fun consume(character: Char): Boolean {
            if (position >= source.length || source[position] != character) return false
            position++
            return true
        }
    }
}
