"""Tests for HuggingFace fetcher."""


import responses

from Backend.hf_fetcher import HF_MODELS_API, HF_PAPERS_API, fetch_hf_data


class TestFetchHFData:
    @responses.activate
    def test_fetch_papers_success(self, sample_hf_papers):
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=sample_hf_papers,
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=[],
            status=200,
        )

        result = fetch_hf_data()
        assert len(result["papers"]) == 2
        assert result["papers"][0]["title"] == "Test Paper 1"
        assert "2301.00001" in result["papers"][0]["url"]

    @responses.activate
    def test_fetch_papers_reads_upvotes(self, sample_hf_papers):
        """Upvotes must come from the upvote field, not from numComments."""
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=sample_hf_papers,
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=[],
            status=200,
        )

        result = fetch_hf_data()
        assert result["papers"][0]["upvotes"] == 5
        assert result["papers"][1]["upvotes"] == 3
        # numComments is a different metric and must not leak into upvotes.
        assert result["papers"][0]["upvotes"] != 1

    @responses.activate
    def test_fetch_papers_reads_nested_upvotes(self):
        """The live API nests the upvote count inside the paper object."""
        payload = [
            {"paper": {"id": "2612.01883", "title": "Paper", "upvotes": 57}, "numComments": 1},
        ]
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=payload,
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=[],
            status=200,
        )

        result = fetch_hf_data()
        assert result["papers"][0]["upvotes"] == 57

    @responses.activate
    def test_fetch_models_success(self, sample_hf_models):
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=[],
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=sample_hf_models,
            status=200,
        )

        result = fetch_hf_data()
        assert len(result["models"]) == 2
        assert result["models"][0]["id"] == "org/model1"
        assert result["models"][0]["downloads"] == 1000

    @responses.activate
    def test_fetch_papers_error_returns_empty(self):
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            status=500,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=[],
            status=200,
        )

        result = fetch_hf_data()
        assert result["papers"] == []
        assert result["models"] == []

    @responses.activate
    def test_fetch_limits_to_5(self):
        many_papers = [
            {"paper": {"id": f"p{i}", "title": f"Paper {i}", "upvotes": i}, "numComments": 0}
            for i in range(10)
        ]
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=many_papers,
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=[],
            status=200,
        )

        result = fetch_hf_data()
        assert len(result["papers"]) == 5

    @responses.activate
    def test_models_use_a_valid_sort_parameter(self, sample_hf_models):
        """The API rejects "trending" with a 400; "trendingScore" is valid."""
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=[],
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json=sample_hf_models,
            status=200,
        )

        fetch_hf_data()

        assert "sort=trendingScore" in responses.calls[-1].request.url

    @responses.activate
    def test_invalid_sort_is_not_retried(self):
        """A 400 from the API must not be retried three times."""
        responses.add(
            responses.GET,
            HF_PAPERS_API,
            json=[],
            status=200,
        )
        responses.add(
            responses.GET,
            HF_MODELS_API,
            json={"error": "Invalid sort parameter"},
            status=400,
        )

        result = fetch_hf_data()

        assert result["models"] == []
        assert len(responses.calls) == 2
