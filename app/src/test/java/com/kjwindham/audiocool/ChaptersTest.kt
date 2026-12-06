package com.kjwindham.audiocool

import com.kjwindham.audiocool.data.Note
import com.kjwindham.audiocool.data.Recording
import com.kjwindham.audiocool.data.Session
import com.kjwindham.audiocool.data.TranscriptSegment
import com.kjwindham.audiocool.data.paragraphs
import com.kjwindham.audiocool.summarize.SummaryPrompts
import com.kjwindham.audiocool.summarize.chapterKey
import com.kjwindham.audiocool.summarize.chapters
import com.kjwindham.audiocool.summarize.cutAtTopics
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Chapters: a talk without slides is cut where it turns to something else, each with a title; and no two share a key. */
class ChaptersTest {
    @Test
    fun aLongTalkIsCutWhereItTurnsToSomethingElse() {
        // Ten paragraphs on sleep, then ten on caffeine, 60 words each: 1,200 words.
        val paras = paragraphs(talk(10, 10), emptyList())
        assertEquals(20, paras.size)
        val sections = cutAtTopics(paras, live = false)
        assertEquals(listOf(10, 10), sections.map { it.size })
        assertEquals(true, sections[1].first().text.contains("caffeine"))
    }

    @Test
    fun whileItsTranscribedACutWaitsForEnoughAndThenStaysPut() {
        // Not enough after the furthest place a cut could go: one open section.
        assertEquals(listOf(16), cutAtTopics(paragraphs(talk(10, 6), emptyList()), live = true).map { it.size })
        // Enough: cut at the turn, and more talk doesn't move it.
        assertEquals(10, cutAtTopics(paragraphs(talk(10, 8), emptyList()), live = true).first().size)
        assertEquals(10, cutAtTopics(paragraphs(talk(10, 14), emptyList()), live = true).first().size)
    }

    @Test
    fun aChaptersTitleAndSummaryAreReadFromTheReply() {
        assertEquals(
            "Caffeine and timing" to "Caffeine's half-life is five to six hours, so an afternoon coffee is still there at bedtime.",
            SummaryPrompts.parseChapter("Title: Caffeine and timing\nSummary: Caffeine's half-life is five to six hours, so an afternoon coffee is still there at bedtime."),
        )
        assertEquals(
            "Sleep cycles" to "Sleep comes in cycles of about ninety minutes, with more REM sleep toward morning.",
            SummaryPrompts.parseChapter("**Title:** \"Sleep cycles\"\n\n**Summary:** Sleep comes in cycles of about ninety minutes, with more REM sleep toward morning."),
        )
        // No title line: it's all summary.
        assertEquals(null to "Sleep comes in cycles of about ninety minutes.", SummaryPrompts.parseChapter("Sleep comes in cycles of about ninety minutes."))
    }

    @Test
    fun photosTakenAtTheSameMomentStartOneChapter() {
        // Two photos in a pause of the recording (or within one second, from the gallery) are at the same place in it.
        val rec = Recording("r1", "a.m4a", 0, 120_000, transcript = listOf(TranscriptSegment(1_000, 9_000, "Welcome."), TranscriptSegment(31_000, 39_000, "On to sleep.")))
        val first = Note("p1", "", 1, "r1", 30_000, photo = "photo-p1.jpg", photoText = "Sleep cycles\nNinety minutes each")
        val second = Note("p2", "", 2, "r1", 30_000, photo = "photo-p2.jpg", photoText = "REM sleep\nMore toward morning")
        fun chaptersWith(vararg photos: Note) = chapters(Session("s", "Talk", 0, 0, recordings = listOf(rec), notes = photos.toList())) { null }

        val chs = chaptersWith(first, second)
        assertEquals(listOf(chapterKey("r1", 0), chapterKey("r1", 30_000)), chs.map { it.key })
        assertEquals(first, chs[1].photo)
        assertEquals("On to sleep.", chs[1].speech)
        // The second is one more slide of that chapter, for the model to read.
        assertTrue(SummaryPrompts.chapter(chs[1]).contains(
            "Slide (photo of the screen):\nSleep cycles\nNinety minutes each\n\nSlide (photo of the screen):\nREM sleep\nMore toward morning\n\nWhat was said:\nOn to sleep.",
        ))
        // Its text alone makes the chapter worth a summary; the same slide twice is read once.
        assertFalse(chaptersWith(first.copy(photoText = null), second)[1].slight)
        assertEquals(1, Regex("Slide \\(photo").findAll(SummaryPrompts.chapter(chaptersWith(first, second.copy(photoText = first.photoText))[1])).count())
    }

    @Test
    fun noTwoChaptersHaveTheSameKeyHoweverOddTheSession() {
        // Two recordings with one id, as a damaged session.json could hold: both would start a chapter with the same key.
        val one = Recording("r1", "a.m4a", 0, 60_000, transcript = listOf(TranscriptSegment(1_000, 9_000, "The first recording.")))
        val other = Recording("r1", "b.m4a", 100_000, 60_000, transcript = listOf(TranscriptSegment(1_000, 9_000, "The second recording.")))
        val chs = chapters(Session("s", "Talk", 0, 0, recordings = listOf(one, other))) { null }
        assertEquals(listOf(chapterKey("r1", 0)), chs.map { it.key })
        assertEquals("The first recording.", chs.single().speech)
    }

    /** [sleep] paragraphs about sleep, then [caffeine] about caffeine, 60 words each, a pause between. */
    private fun talk(sleep: Int, caffeine: Int): Recording {
        val sleepWords = "sleep cycles dream memory brain night rest deep REM tired".split(' ')
        val caffeineWords = "caffeine coffee espresso half-life tea cup afternoon jitters dose adenosine".split(' ')
        val segments = (0 until sleep + caffeine).map { i ->
            val pool = if (i < sleep) sleepWords else caffeineWords
            val text = (0 until 60).joinToString(" ") { j -> if (j % 3 == 0) pool[(i * 7 + j) % pool.size] else listOf("so", "the", "and", "we", "it")[j % 5] }
            TranscriptSegment(i * 30_000L, i * 30_000L + 25_000, text)
        }
        return Recording("r1", "a.m4a", 0, 3_600_000, transcript = segments)
    }
}
